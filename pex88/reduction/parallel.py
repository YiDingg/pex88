"""Per-net parallel reduction for plan generation.

The Web service builds plans in a thread of a multi-threaded process, where
forking a worker pool is unsafe.  Asking ``build_plan`` for more than one
process therefore spawns one clean child (``python -m pex88.reduction.parallel``)
which parses the DSPF and forks its own pool; only the per-net reduction
results travel back, pickled.  The parent still assembles the plan and the
coupling selection, so behaviour and caches stay unchanged.
"""

import json
import multiprocessing
import os
import pickle
import subprocess
import sys
import tempfile
from pathlib import Path

DEFAULT_PROCESSES = 8


def resolve_processes(requested, nets, cap=None):
    """Worker count for a plan build.

    ``requested`` 0 or None means auto: at most ``cap`` (default 8) workers,
    at most one per 8 nets but never fewer than two when there are two nets.
    """
    try:
        cap = int(cap or DEFAULT_PROCESSES)
    except (TypeError, ValueError):
        cap = DEFAULT_PROCESSES
    cap = max(1, cap)
    try:
        cpus = os.cpu_count() or 1
    except Exception:
        cpus = 1
    nets = max(0, int(nets or 0))
    if nets <= 1:
        return 1
    if requested:
        try:
            value = int(requested)
        except (TypeError, ValueError):
            value = 0
        if value > 0:
            return max(1, min(value, cpus, nets))
    want = max(2, nets // 8)
    return max(1, min(cap, cpus, want, nets))


# --------------------------------------------------------------------------
# Child side
# --------------------------------------------------------------------------

_G = {}


def _reduce_name(name):
    """Reduce one net inside a forked worker; return a picklable tuple."""
    from . import core, graph

    try:
        net = _G["parsed"].nets[name]
        item = core.reduce_graph(
            graph.build(net, ground_net=_G["ground"], node_net=_G["node_net"],
                        source_total=_G["cap_totals"][name],
                        external_caps=graph.graph_couplings(_G["external"][name])),
            kcc=_G["kcc"], max_nodes=_G["max_nodes"],
            max_r_error=_G["max_r_error"], algorithm=_G["algorithm"],
            ground_mode=_G["ground_mode"], is_ground=(name == _G["ground"]),
            negative_policy=_G.get("negative_policy", "skip"),
            ticer_degree=_G.get("ticer_degree", 0))
    except core.UnsafeNet as exc:
        return name, None, str(exc)
    except core.TooLarge as exc:
        return name, None, str(exc)
    except Exception as exc:  # keep one bad net from killing the plan
        return name, None, "reduction failed: %s" % exc
    return name, item, None


def _emit(payload):
    sys.stdout.write(json.dumps(payload) + "\n")
    sys.stdout.flush()


def _run_child(request_path):
    from ..parasitics import dspf
    from . import graph

    request = json.loads(Path(request_path).read_text(encoding="utf-8"))
    parsed = dspf.parse(request["source"])
    ground = request["ground"]
    node_net, cap_totals, external = graph.cap_inventory(parsed, ground, request.get("technology", ""))
    names = list(parsed.nets)
    processes = max(1, int(request.get("processes") or 1))
    _G.update(parsed=parsed, node_net=node_net, ground=ground,
              cap_totals=cap_totals, external=external,
              kcc=request["kcc"], max_nodes=request["max_nodes"],
              max_r_error=request["max_r_error"],
              algorithm=request["algorithm"],
              ground_mode=request["ground_mode"],
              negative_policy=request.get("negative_policy", "skip"),
              ticer_degree=request.get("ticer_degree", 0))

    reductions = {}
    skipped = []
    warnings = list(parsed.warnings)
    total = len(names)
    _emit({"event": "processes", "value": processes,
           "nets": total})
    _emit({"event": "progress", "done": 0, "total": total,
           "current": "preparing"})
    if processes <= 1:
        for index, name in enumerate(names, 1):
            net_name, item, reason = _reduce_name(name)
            if reason:
                skipped.append({"net": net_name, "reason": reason})
            elif item is None:
                skipped.append({"net": net_name,
                                "reason": "no terminals or no C"})
            else:
                reductions[net_name] = item
            _emit({"event": "progress", "done": index, "total": total,
                   "current": name})
    else:
        context = multiprocessing.get_context("fork")
        with context.Pool(processes) as pool:
            for index, (net_name, item, reason) in enumerate(
                    pool.imap_unordered(_reduce_name, names, chunksize=1), 1):
                if reason:
                    skipped.append({"net": net_name, "reason": reason})
                elif item is None:
                    skipped.append({"net": net_name,
                                    "reason": "no terminals or no C"})
                else:
                    reductions[net_name] = item
                _emit({"event": "progress", "done": index, "total": total,
                       "current": net_name})

    payload = {"reductions": reductions, "skipped": skipped,
               "warnings": warnings, "processes": processes}
    result = Path(request["result"])
    tmp = result.with_suffix(result.suffix + ".part")
    with tmp.open("wb") as handle:
        pickle.dump(payload, handle, protocol=pickle.HIGHEST_PROTOCOL)
    os.replace(str(tmp), str(result))
    _emit({"event": "done", "total": total})


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 1:
        sys.stderr.write("usage: python -m pex88.reduction.parallel <request.json>\n")
        return 2
    _run_child(argv[0])
    return 0


# --------------------------------------------------------------------------
# Parent side
# --------------------------------------------------------------------------

def _package_root():
    return str(Path(__file__).resolve().parents[2])


def request_payload(source, ground, options, processes, result_path):
    """Build the child request; every option the child honours must be listed."""
    return {
        "source": str(source),
        "ground": ground,
        "result": str(result_path),
        "processes": int(processes),
        "kcc": int(options["kcc"]),
        "max_nodes": int(options["max_nodes"]),
        "max_r_error": float(options["max_r_error"]),
        "algorithm": options.get("algorithm") or "auto",
        "ground_mode": options.get("ground_mode") or "rc",
        "technology": options.get("technology") or "",
        "negative_policy": options.get("negative_policy") or "skip",
        "ticer_degree": int(options.get("ticer_degree") or 0),
    }


def build_parallel(source, ground, options, processes, progress=None):
    """Run the per-net reduction in a clean child; return the worker payload."""
    workdir = tempfile.mkdtemp(prefix="pex88-plan-")
    request_path = Path(workdir) / "request.json"
    result_path = Path(workdir) / "result.pkl"
    request = request_payload(source, ground, options, processes, result_path)
    request_path.write_text(json.dumps(request), encoding="utf-8")
    env = dict(os.environ)
    root = _package_root()
    env["PYTHONPATH"] = root + (os.pathsep + env["PYTHONPATH"]
                                if env.get("PYTHONPATH") else "")
    cmd = [sys.executable, "-m", "pex88.reduction.parallel", str(request_path)]
    stderr_tail = []
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, env=env,
                                universal_newlines=True, bufsize=1)
        for line in proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get("event") == "progress" and progress:
                progress(int(event.get("done") or 0),
                         int(event.get("total") or 0),
                         event.get("current") or "")
        stderr_text = proc.stderr.read() if proc.stderr else ""
        code = proc.wait()
        if code != 0:
            raise RuntimeError("parallel plan child exited %d: %s" %
                               (code, (stderr_text or "").strip()[-800:]))
        if not result_path.is_file():
            raise RuntimeError("parallel plan child left no result")
        with result_path.open("rb") as handle:
            return pickle.load(handle)
    finally:
        for path in (request_path, result_path,
                     result_path.with_suffix(result_path.suffix + ".part")):
            try:
                path.unlink()
            except OSError:
                pass
        try:
            os.rmdir(workdir)
        except OSError:
            pass


if __name__ == "__main__":
    sys.exit(main())
