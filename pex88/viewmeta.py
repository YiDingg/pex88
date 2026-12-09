"""Self-describing metadata for every view PEX88 creates.

``pex88_info.json`` sits next to the view's OA/DSPF files and records what the
view is, which job produced it, the View details flow at creation time, the RC
reduction settings and statistics, and the file list.  A view therefore stays
traceable after the job directory is cleaned up or the tool is upgraded.

The overwrite dialog reads the old file through :func:`read` and compares it
with :func:`expected` so the user sees exactly what would change.
"""

import hashlib
from datetime import datetime
from pathlib import Path

from . import __version__
from .util import atomic_write_json, read_json

FILENAME = "pex88_info.json"
SCHEMA = "pex88_info/1"

KIND_LABELS = {
    "post_view": "post-simulation view",
    "rc_view": "reduced-RC schematic view",
}

# (label, key path) pairs shown in the overwrite dialog and used for the diff.
FLAT_FIELDS = [
    ("Kind", ("identity", "kind")),
    ("View type", ("identity", "view_type")),
    ("Job", ("source", "job_id")),
    ("Cell", ("source", "cell")),
    ("Technology", ("source", "technology")),
    ("Level", ("source", "level")),
    ("Corner", ("source", "corner")),
    ("Temperature", ("source", "temp")),
    ("Netlist", ("source", "netlist")),
    ("Netlist size", ("source", "netlist_info", "size")),
    ("Algorithm", ("reduction", "algorithm")),
    ("Ground net", ("reduction", "ground_mode")),
    ("K CC", ("reduction", "kcc")),
    ("Max nodes", ("reduction", "max_nodes")),
    ("Max R error", ("reduction", "max_r_error")),
    ("Nets reduced", ("reduction", "totals", "nets_reduced")),
    ("R elements", ("reduction", "totals", "reduced_r_elements")),
    ("C elements", ("reduction", "totals", "reduced_c_elements")),
    ("CC pairs", ("reduction", "totals", "cc_pairs")),
    ("PEX88", ("tool", "version")),
]


def _stamp():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _md5(path):
    digest = hashlib.md5()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                digest.update(chunk)
    except OSError:
        return ""
    return digest.hexdigest()


def _stat_stamp(path):
    path = Path(path)
    try:
        st = path.stat()
    except OSError:
        return {"path": str(path), "size": 0, "mtime": ""}
    return {
        "path": str(path),
        "size": st.st_size,
        "mtime": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
    }


def _file_stamp(path):
    path = Path(path)
    try:
        st = path.stat()
    except OSError:
        return {"path": str(path), "size": 0, "mtime": "", "md5": ""}
    return {
        "path": str(path),
        "size": st.st_size,
        "mtime": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
        "md5": _md5(path),
    }


def _view_files(view_dir):
    rows = []
    try:
        entries = sorted(Path(view_dir).iterdir(), key=lambda p: p.name)
    except OSError:
        return rows
    for path in entries:
        if path.name == FILENAME:
            continue
        try:
            st = path.stat()
        except OSError:
            continue
        rows.append({
            "name": path.name,
            "size": st.st_size,
            "mtime": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
            "dir": path.is_dir(),
        })
    return rows


def _view_details(job, cfg):
    """Condense ``details.build_details`` into the snapshot stored in the view."""
    try:
        from . import details as details_mod
        data = details_mod.build_details(job, cfg or {})
    except Exception as exc:  # a broken job record must not block the view
        return {"available": False, "error": str(exc)}
    steps = [{"id": s.get("id"), "label": s.get("label"),
              "status": s.get("status"), "time": s.get("time") or "",
              "detail": s.get("detail") or ""}
             for s in data.get("steps") or []]
    setup = [{"label": s.get("label"), "value": s.get("value")}
             for s in data.get("setup") or []]
    outputs = [{"label": o.get("label"), "path": o.get("path"),
                "size": o.get("size"), "exists": o.get("exists")}
               for o in data.get("outputs") or []]
    return {"available": True, "steps": steps, "setup": setup,
            "outputs": outputs}


def build(job, cfg, info, kind="post_view", reduction=None):
    """Assemble the metadata dict for a view that was just created."""
    spec = job.get("spec") or {}
    view_dir = Path(info.get("view_path") or "")
    netlist = info.get("source") or ""
    cdl = ""
    task = Path(job.get("task_dir") or "")
    if str(task) and task.is_dir():
        candidate = task / "in" / ("%s.cdl" % (info.get("cell") or ""))
        if candidate.is_file():
            cdl = str(candidate)
    meta = {
        "schema": SCHEMA,
        "tool": {"name": "PEX88", "version": __version__, "created": _stamp()},
        "identity": {
            "kind": kind,
            "label": KIND_LABELS.get(kind, kind),
            "lib": info.get("lib"),
            "cell": info.get("cell"),
            "view": info.get("view_name"),
            "view_path": str(view_dir),
            "view_type": info.get("view_type"),
            "format": info.get("format"),
        },
        "source": {
            "job_id": job.get("id"),
            "cell": job.get("cell") or spec.get("cell"),
            "technology": spec.get("technology"),
            "level": spec.get("level"),
            "corner": spec.get("corner"),
            "temp": spec.get("temp"),
            "format": spec.get("format"),
            "task_dir": job.get("task_dir") or "",
            "netlist": netlist,
            "netlist_info": _file_stamp(netlist) if netlist else None,
            "cdl": cdl,
        },
        "view_details": _view_details(job, cfg),
        "reduction": reduction,
        "files": _view_files(view_dir),
    }
    return meta


def expected(job, cfg, info, kind="post_view", reduction=None):
    """Metadata that *would* be written now, for the overwrite diff.

    The file list and View details flow are creation-time facts of the old
    view, so the comparison only covers identity/source/reduction fields.
    """
    spec = job.get("spec") or {}
    netlist = info.get("source") or ""
    return {
        "tool": {"version": __version__},
        "identity": {"kind": kind, "view_type": info.get("view_type")},
        "source": {
            "job_id": job.get("id"),
            "cell": job.get("cell") or spec.get("cell"),
            "technology": spec.get("technology"),
            "level": spec.get("level"),
            "corner": spec.get("corner"),
            "temp": spec.get("temp"),
            "netlist": netlist,
            "netlist_info": _stat_stamp(netlist) if netlist else None,
        },
        "reduction": reduction,
    }


def write(view_dir, meta):
    path = Path(view_dir) / FILENAME
    atomic_write_json(path, meta)
    return path


def read(view_dir):
    """Return the stored metadata, or ``None`` for views created before it."""
    path = Path(view_dir) / FILENAME
    if not path.is_file():
        return None
    data = read_json(path, default=None)
    return data if isinstance(data, dict) else None


def _lookup(meta, path):
    node = meta
    for key in path:
        if not isinstance(node, dict):
            return None
        node = node.get(key)
    return node


def flatten(meta):
    return {label: _lookup(meta, path) for label, path in FLAT_FIELDS}


def diff(old, new):
    """Rows for the overwrite dialog: label, old value, new value, changed."""
    if not new:
        return []
    old_flat = flatten(old) if old else {}
    new_flat = flatten(new)
    rows = []
    for label, _path in FLAT_FIELDS:
        before = old_flat.get(label)
        after = new_flat.get(label)
        if after is None:
            # The new run does not know this value yet (e.g. plan totals at
            # check-view time); leave the row out instead of flagging noise.
            continue
        if before is None and after is None:
            continue
        rows.append({
            "label": label,
            "old": "" if before is None else before,
            "new": "" if after is None else after,
            "changed": before != after,
        })
    return rows


def summary(meta):
    if not meta:
        return None
    identity = meta.get("identity") or {}
    source = meta.get("source") or {}
    tool = meta.get("tool") or {}
    reduction = meta.get("reduction") or {}
    totals = reduction.get("totals") or {}
    return {
        "created": tool.get("created") or "",
        "version": tool.get("version") or "",
        "kind": identity.get("kind") or "",
        "label": identity.get("label") or "",
        "job_id": source.get("job_id") or "",
        "cell": source.get("cell") or "",
        "technology": source.get("technology") or "",
        "level": source.get("level") or "",
        "corner": source.get("corner") or "",
        "temp": source.get("temp"),
        "netlist": source.get("netlist") or "",
        "algorithm": reduction.get("algorithm") or "",
        "ground_mode": reduction.get("ground_mode") or "",
        "kcc": reduction.get("kcc"),
        "nets_reduced": totals.get("nets_reduced"),
        "r_elements": totals.get("reduced_r_elements"),
        "c_elements": totals.get("reduced_c_elements"),
        "cc_pairs": totals.get("cc_pairs"),
    }
