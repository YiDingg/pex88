"""Calibre PEX backends for T28 (xRC), T12 (xACT) and GF22 (xACT template).

The command sequences and deck patches come from the verified pexhost smoke
runs.  Everything technology-specific is read from ``technologies.py`` so a
new host only changes paths in config.json.
"""

import errno
import os
import re
import shutil
from pathlib import Path

from ..cdl import parse_subckt
from ..export import export_lib, new_task_dir, stage_inputs_file
from .. import log, lvsopts, paths, profile, temperature
from ..technologies import technology
from ..util import ToolError, now_iso, read_text, run_cmd, tail_lines, which


def _log(task, text):
    path = Path(task) / "logs" / "run.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(text.rstrip("\n") + "\n")
        handle.flush()


def _stage(update, task, name, pct):
    _log(task, "\n===== [%s] %s =====" % (now_iso(), name))
    update(stage=name, stage_status="running", stage_started=now_iso(), progress=pct)


def _run(cmd, task, cfg, update, env=None, stdin_path=None):
    full_env = profile.environment(cfg)
    full_env.update({key: str(value) for key, value in (env or {}).items()})
    return run_cmd(
        cmd, cwd=task, log_path=Path(task) / "logs" / "run.log",
        env=full_env, timeout=cfg.get("stage_timeout_sec"),
        stdin_path=stdin_path,
        on_pid=lambda pid: update(cmd_pid=pid),
    )


def _check_cancel(job):
    if job.get("status") == "cancelled":
        raise ToolError("Job cancelled")


def backend_flavor(tech, tech_id=""):
    """Which deck flow to run; profiles carry it, old profiles fall back."""
    return (tech or {}).get("backend_flavor") or (
        "gf22" if tech_id == "gf22" else "tsmc")


def deck_family(tech, tech_id=""):
    """Which PDK family the deck belongs to (t28/t12/gf22)."""
    return (tech or {}).get("deck_family") or tech_id or ""


def _prepare(job, cfg, tech, update):
    """Create the task directory and stage GDS/CDL, mirroring PEX45 GF45."""
    spec = job["spec"]
    cell = spec.get("cell") or ""
    if not cell:
        raise ToolError("Missing cell name")
    source_task = None
    if spec.get("task_dir"):
        candidate = Path(spec["task_dir"]).expanduser().resolve()
        if candidate.is_dir():
            source_task = candidate
    task = new_task_dir(spec.get("out_root") or tech["out_root"], cell, layout="v2")
    update(task_dir=str(task), cell=cell,
           source_task_dir=str(source_task) if source_task else "")
    _stage(update, task, "prepare", 5)

    gds = task / "in" / ("%s.gds" % cell)
    cdl = task / "in" / ("%s.cdl" % cell)
    if spec.get("mode") == "lib":
        if not spec.get("lib") or not spec.get("cdslib"):
            raise ToolError("library mode requires library and cds.lib")
        layer_map = (tech.get("settings") or {}).get("layer_map")
        if not layer_map:
            raise ToolError("%s library mode needs a layer_map in its technology settings" % tech["label"])
        _log(task, "Exporting from Virtuoso library: lib=%s cell=%s" % (spec["lib"], cell))
        export_lib(task, cell, spec["lib"], spec.get("view", "layout"),
                   spec.get("cdl_view", "schematic"), spec["cdslib"], layer_map)
    else:
        gds_src, cdl_src = spec.get("gds"), spec.get("cdl")
        if source_task and (not gds_src or not cdl_src):
            gds_src = gds_src or str(source_task / "in" / ("%s.gds" % cell))
            cdl_src = cdl_src or str(source_task / "in" / ("%s.cdl" % cell))
        if not gds_src or not cdl_src:
            raise ToolError("File mode requires both GDS and CDL")
        _log(task, "Copying inputs: %s / %s" % (gds_src, cdl_src))
        stage_inputs_file(task, cell, gds_src, cdl_src, layout="v2")

    if not gds.is_file() or not gds.stat().st_size:
        raise ToolError("GDS missing or empty: %s" % gds)
    if not cdl.is_file() or not cdl.stat().st_size:
        raise ToolError("CDL missing or empty: %s" % cdl)
    sub = parse_subckt(cdl, cell)
    if not sub or sub["name"].lower() != cell.lower():
        raise ToolError("Requested top %r has no matching .SUBCKT in %s" % (cell, cdl.name))
    _log(task, "CDL top: %s; %d pins" % (sub["name"], len(sub["pins"])))
    update(pins=sub["pins"], cdl_subckt=sub["name"])
    update(stage_status="done", stage_finished=now_iso(), progress=10)
    return task, gds, cdl, sub


def _copy(src, dst):
    src = Path(src)
    if not src.is_file() or not src.stat().st_size:
        raise ToolError("PDK asset missing or empty: %s" % src)
    shutil.copy2(src, dst)
    return dst


def _contains(path, needle):
    """True when *needle* occurs in the file, scanned in 4 MiB chunks."""
    if not needle:
        return False
    needle = needle.encode() if isinstance(needle, str) else needle
    tail = b""
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(4 * 1024 * 1024)
            if not chunk:
                return False
            if needle in tail + chunk:
                return True
            tail = chunk[-len(needle):]


def _stage_rules(settings, task):
    """Stage the rules file: link it unless a path rewrite is still needed."""
    src = Path(settings["rules"])
    dst = Path(task) / "pdk" / "rules"
    dst.parent.mkdir(parents=True, exist_ok=True)
    old = settings.get("rules_rewrite_from") or ""
    new = settings.get("rules_rewrite_to") or ""
    if old and _contains(src, old):
        with src.open("rb") as fh, dst.open("xb") as out:
            for line in fh:
                out.write(line.replace(old.encode(), new.encode()))
        return dst
    return _link_or_copy(src, dst)


def _rewrite_t12_rule_includes(pdk):
    """Point the small T12 rules file at its siblings in pdk/."""
    rules = Path(pdk) / "rules"
    if not rules.is_file() or rules.stat().st_size > 64 * 1024:
        return
    text = rules.read_text(encoding="utf-8", errors="replace")
    changed = text
    for name in ("rules.C", "rules.R", "rules.xact"):
        changed = re.sub(r'(?im)^(\s*)include\s+%s\s*$' % re.escape(name),
                         lambda m, n=name: '%sinclude "%s"' % (m.group(1), Path(pdk) / n),
                         changed)
    if changed != text:
        rules.write_text(changed, encoding="utf-8")


def _rewrite_deck_paths(text, pdk):
    """Make PDK includes absolute so the deck can live in decks/."""
    pdk = Path(pdk)
    text = re.sub(r'(?im)^(\s*)include\s+\./rules\s*$',
                  lambda m: '%sinclude "%s"' % (m.group(1), pdk / "rules"), text)
    text = text.replace('PEX BA MAPFILE "./BA_mapping"',
                        'PEX BA MAPFILE "%s"' % (pdk / "BA_mapping"))
    text = text.replace("include xact_mapping_9m",
                        'include "%s"' % (pdk / "xact_mapping_9m"))
    return text


def _link_or_copy(src, dst):
    """Stage a large PDK rule file without duplicating its bytes.

    Prefer a hard link (same inode, no extra space, survives PDK path moves),
    fall back to a symlink when the task directory is on another filesystem,
    and copy only when neither link type is permitted.
    """
    src = Path(src)
    if not src.is_file() or not src.stat().st_size:
        raise ToolError("PDK asset missing or empty: %s" % src)
    dst = Path(dst)
    if dst.exists() or dst.is_symlink():
        dst.unlink()
    try:
        os.link(src, dst)
        return dst
    except OSError as exc:
        if exc.errno not in (errno.EXDEV, errno.EPERM, errno.EACCES,
                             errno.EMLINK, errno.EOPNOTSUPP, errno.ENOSYS):
            raise
    try:
        os.symlink(src.resolve(), dst)
        return dst
    except OSError:
        shutil.copy2(src, dst)
        return dst


def _include_source_added(cdl, added):
    """Add the PDK source.added include so fixed passives netlist correctly.

    auCdl exports fixed resistors/capacitors (rupolym, cfmom_2t, ...) as X
    instances but does not emit their definitions; the PDK ships empty
    .SUBCKT stubs in source.added. Calibre refuses such a source with
    "No matching .SUBCKT" unless the file is included.
    """
    cdl, added = Path(cdl), Path(added)
    if not cdl.is_file() or not added.is_file():
        return
    text = cdl.read_text(encoding="utf-8", errors="replace")
    if re.search(r"(?im)^\s*\.INCLUDE\s+.*source\.added", text):
        return
    line = '.INCLUDE "%s"\n' % added.resolve()
    cdl.write_text(line + text, encoding="utf-8")


def _sub_once(text, pattern, replacement, what):
    result, count = re.subn(pattern, replacement, text, count=1, flags=re.M)
    if count != 1:
        raise ToolError("Deck changed: expected one %s, found %d" % (what, count))
    return result


def _netlist_format(name):
    return {"dspf": ("DSPF", "dspf"), "spectre": ("SPECTRE", "spectre"),
            "calibreview": ("CALIBREVIEW", "calibreview"),
            "hspice": ("HSPICE", "pex.netlist")}[name]


def _patch_tsmc_deck(text, cell, fmt, level):
    """Patch the TSMC wrapper: inputs, report, one output format, gate level."""
    text = _sub_once(text, r'^[ \t]*LAYOUT PRIMARY[ \t]+"lvs_top"[ \t]*$',
                     'LAYOUT PRIMARY "%s"' % cell, "LAYOUT PRIMARY")
    text = _sub_once(text, r'^[ \t]*LAYOUT PATH[ \t]+"lvs_top\.gds"[ \t]*$',
                     'LAYOUT PATH "in/%s.gds"' % cell, "LAYOUT PATH")
    text = _sub_once(text, r'^[ \t]*SOURCE PRIMARY[ \t]+"lvs_top"[ \t]*$',
                     'SOURCE PRIMARY "%s"' % cell, "SOURCE PRIMARY")
    text = _sub_once(text, r'^[ \t]*SOURCE PATH[ \t]+"lvs_top\.cdl"[ \t]*$',
                     'SOURCE PATH "in/%s.cdl"' % cell, "SOURCE PATH")
    text = _sub_once(text, r'^[ \t]*LVS REPORT[ \t]+"lvs\.rep"[ \t]*$',
                     'LVS REPORT "lvs/lvs.report"', "LVS REPORT")
    keyword, ext = _netlist_format(fmt)
    line = 'PEX NETLIST "out/%s.%s" %s SOURCENAMES GROUND VSS LOCATION RCNAMED' % (cell, ext, keyword)
    text, count = re.subn(r'^[ \t]*PEX NETLIST[ \t]+"net\.dist"[ \t]+(?:HSPICE|DSPF|SPECTRE|CALIBREVIEW)[^\n]*$',
                          line, text, count=1, flags=re.M)
    if count != 1:
        raise ToolError("Deck changed: expected one active PEX NETLIST output")
    # Every remaining active PEX NETLIST line (net.simple) also wants source names.
    text = re.sub(r'^([ \t]*PEX NETLIST[^\n]*?)\bLAYOUTNAMES\b',
                  lambda m: m.group(1) + "SOURCENAMES", text, flags=re.M)
    text = re.sub(r'^([ \t]*PEX NETLIST SIMPLE\b)', r'//\1', text, flags=re.M)
    # Do not exclude power nets: let decoupling/MOM parasitics on supply nets extract.
    text = re.sub(r'^([ \t]*PEX EXTRACT EXCLUDE\b[^\n]*)$', r'//\1', text, flags=re.M)
    # level is handled at extraction time (xcell/hcell black-boxing, -g on -fmt);
    # LVS RECOGNIZE GATES belongs to LVS comparison and must stay untouched.
    return text


def _list_entry(raw):
    raw = raw.split("#", 1)[0].split("//", 1)[0].strip()
    return raw


def _merge_into(dst, extras):
    """Put extra lists in front of the existing file, de-duplicated."""
    seen, out = set(), []
    for src in [Path(p) for p in extras] + [Path(dst)]:
        if not src.is_file():
            raise ToolError("xcell/hcell list not found: %s" % src)
        for raw in src.read_text(encoding="utf-8", errors="replace").splitlines():
            item = _list_entry(raw)
            if item and item not in seen:
                seen.add(item)
                out.append(item)
    Path(dst).write_text("\n".join(out) + "\n", encoding="utf-8")


def _xcell_hits(cdl_text, xcell_text):
    """{model: instance count} for CDL X instances listed in the xcell file."""
    import fnmatch

    patterns = []
    for raw in xcell_text.splitlines():
        item = _list_entry(raw)
        if item:
            # T12 rows are "pattern model flags"; T28 rows are just the pattern.
            patterns.append(item.split()[0])
    if not patterns:
        return {}
    hits = {}
    # Count only the first .SUBCKT block: T28 CDLs wrap the model in a helper
    # subckt, and scanning every block would count the same device twice.
    in_top = False
    seen_subckt = 0
    for raw in cdl_text.splitlines():
        line = raw.strip()
        low = line.lower()
        if low.startswith(".subckt"):
            seen_subckt += 1
            in_top = seen_subckt == 1
            continue
        if low.startswith(".ends"):
            in_top = False
            continue
        if not in_top or not line or line[:1] in ("*", ".") or line[:1].lower() != "x":
            continue
        tokens = line.split()
        if len(tokens) < 2:
            continue
        # CDL: Xname node... model param=value ... -> model sits right before
        # the first key=value token; with no parameters it is the last token.
        model = tokens[-1]
        for idx, token in enumerate(tokens[1:], 1):
            if "=" in token:
                model = tokens[idx - 1]
                break
        for pat in patterns:
            if fnmatch.fnmatch(model.lower(), pat.lower()):
                hits[model] = hits.get(model, 0) + 1
                break
    return hits

def xcell_hits_for(tech, cdl_path):
    """Scan a CDL file against the technology's PDK xcell list.

    Used by the Web preflight so the dialog can appear before the job starts.
    """
    settings = (tech or {}).get("settings") or {}
    deck = settings.get("deck")
    if not deck or not cdl_path:
        return {}
    listed = Path(deck).parent / "xcell"
    if not listed.is_file():
        return {}
    cdl = Path(cdl_path)
    if not cdl.is_file():
        return {}
    try:
        return _xcell_hits(cdl.read_text(encoding="utf-8", errors="replace"),
                           listed.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return {}


def _stage_tsmc(task, tech, cell, fmt, level, family, temp=27, corner=None, lvs=None,
                 xcell=None, hcell=None):
    settings = tech["settings"]
    deck = Path(settings["deck"])
    if not deck.is_file():
        raise ToolError("PDK deck not found: %s" % deck)
    text = deck.read_text(encoding="utf-8", errors="replace")
    text = _patch_tsmc_deck(text, cell, fmt, level)
    if lvs:
        text = lvsopts.apply_virtual_connect(
            text, lvs.get("virtual_connect"), lvs.get("names") or [])
    pdk = Path(deck).parent
    task_pdk = Path(task) / "pdk"
    task_pdk.mkdir(parents=True, exist_ok=True)
    text = _rewrite_deck_paths(text, task_pdk)
    (Path(task) / "decks" / "lvs.deck").write_text(text, encoding="utf-8")
    header = 'tvf::VERBATIM {\n#DEFINE RC_DECK'
    temperature_line = 'PEX EXTRACT TEMPERATURE %d' % temp
    text, count = re.subn(r'^[ \t]*PEX EXTRACT TEMPERATURE\b[^\n]*',
                          temperature_line, text, flags=re.M)
    if count > 1:
        raise ToolError("Multiple active PEX EXTRACT TEMPERATURE lines in PDK wrapper")
    if count == 0:
        header += '\n' + temperature_line
    pex, count = re.subn(r'tvf::VERBATIM[ \t]*\{', header, text, count=1)
    if count != 1:
        raise ToolError("Missing TVF verbatim block in PDK wrapper")
    (Path(task) / "decks" / "pex.deck").write_text(pex, encoding="utf-8")

    # T12's dfm_device includes ./DFM/variable_file relative to the run
    # directory, so DFM stays at the task root as a link into the PDK.
    # T28 includes the PDK DFM by absolute path and needs no copy.
    if family == "t12":
        dfm = pdk / "DFM"
        if not dfm.is_dir():
            raise ToolError("PDK DFM directory missing: %s" % dfm)
        try:
            os.symlink(dfm.resolve(), Path(task) / "DFM")
        except OSError:
            shutil.copytree(dfm, Path(task) / "DFM")
    for entry in ("source.added", "xcell"):
        _copy(pdk / entry, task_pdk / entry)
    if level == "gate" and xcell:
        _merge_into(task_pdk / "xcell", [xcell])
    if level == "gate" and hcell:
        _copy(Path(hcell), task_pdk / "hcell")
    _include_source_added(task / "in" / ("%s.cdl" % cell), task_pdk / "source.added")
    if family == "t28":
        for entry in ("xrc_mapping", "BA_mapping"):
            _copy(pdk / entry, task_pdk / entry)
        _stage_rules(settings, task)
    else:
        corner_id = corner or tech["default_corner"]
        base = Path(settings["corner_root"]) / corner_id / "Tech"
        # typical/ puts the tech files directly; cbest/ etc. use one
        # <corner>/ subdirectory (the _T variant is a temperature-adjusted copy).
        techdir = base if (base / "rules").is_file() else base / corner_id
        if not (techdir / "rules").is_file():
            raise ToolError("No T12 tech files for corner %s under %s" % (corner_id, base))
        for entry in ("rules", "rules.C", "rules.R", "rules.xact"):
            if entry == "rules":
                # Small wrapper whose include paths are rewritten below, so it
                # must be a private copy rather than a link into the PDK.
                shutil.copy2(techdir / entry, task_pdk / entry)
            else:
                _link_or_copy(techdir / entry, task_pdk / entry)
        for pattern in ("*.ptf", "*.mipt"):
            matches = sorted(techdir.glob(pattern))
            if not matches:
                raise ToolError("Missing %s under %s" % (pattern, techdir))
            for match in matches:
                _link_or_copy(match, task_pdk / match.name)
        for key in ("ba_mapping", "xact_mapping"):
            _copy(settings[key], task_pdk / Path(settings[key]).name)
        _rewrite_t12_rule_includes(task_pdk)
    return Path(task) / "decks" / "lvs.deck", Path(task) / "decks" / "pex.deck"


def _gf22_deck(template, cell, stack_dir, corner, fmt, temp=27):
    text = template
    keyword, ext = _netlist_format(fmt)
    values = {"<layout.gds>": "in/%s.gds" % cell, "<topcell>": cell,
              "<source.cdl>": "in/%s.cdl" % cell, "<beol_stack>": stack_dir,
              "<corner>": corner}
    for key, value in values.items():
        if key not in text:
            raise ToolError("Missing %s in GF22 official template" % key)
        text = text.replace(key, value)
    text, count = re.subn(r'^([ \t]*PEX NETLIST[ \t]+)"[^"]+"[ \t]+DSPF[^\n]*$',
                          r'\1"%s.%s" %s SOURCENAMES RCNAMED LOCATION' % (cell, ext, keyword),
                          text, count=1, flags=re.M)
    if count != 1:
        raise ToolError("GF22 template has no active PEX NETLIST DSPF line")
    # Do not exclude power nets: let decoupling/MOM parasitics on supply nets extract.
    text = re.sub(r'^([ \t]*PEX EXTRACT EXCLUDE\b[^\n]*)$', r'//\1', text, flags=re.M)
    text, count = re.subn(r'^[ \t]*PEX EXTRACT TEMPERATURE\b[^\n]*',
                          lambda _: 'PEX EXTRACT TEMPERATURE %d' % temp, text, flags=re.M)
    if count != 1:
        raise ToolError("GF22 template must have one active PEX EXTRACT TEMPERATURE line")
    return text


def _lvs_source_detail(task):
    """Pull the netlist-compiler errors out of lvs.report for the job message."""
    report = paths.lvs_report(task)
    if not report.is_file():
        return ""
    errors = []
    for line in read_text(report).splitlines()[:80]:
        low = line.strip().lower()
        if low.startswith("error:") or "no matching" in low:
            errors.append(line.strip())
    return "; ".join(errors[:6])


def _command_output(result):
    """Accept run_cmd's (rc, text) tuple; tolerate mocks returning None or text."""
    if isinstance(result, tuple) and len(result) > 1:
        return result[1] if isinstance(result[1], str) else ""
    return result if isinstance(result, str) else ""


def _extraction_mode(text):
    """Read Calibre's `PEX EXTRACTION MODE` line from a stage log."""
    match = re.search(r"PEX EXTRACTION MODE:\s*(.+)", text or "")
    return match.group(1).strip() if match else ""


def _run_tsmc(task, cfg, update, family, threads, fmt, level, hcell=None):
    _stage(update, task, "lvs", 15)
    lvs_deck = Path(task) / "decks" / "lvs.deck"
    pex_deck = Path(task) / "decks" / "pex.deck"
    xcell = Path(task) / "pdk" / "xcell"
    hcell_path = Path(task) / "pdk" / "hcell"
    gate = level == "gate"

    # LVS keeps the v0.8.8 command line: -xcell is always passed.
    lvs_lists = ["-xcell", str(xcell)] if xcell.is_file() else []
    if gate and hcell and hcell_path.is_file():
        lvs_lists += ["-hcell", str(hcell_path)]

    # Extraction: only gate level black-boxes the listed devices.  Calibre
    # rejects -hcell on -fmt, so -fmt gets -xcell and the -g switch only.
    ext_xcell = ["-xcell", str(xcell)] if (gate and xcell.is_file()) else []
    ext_hcell = ["-hcell", str(hcell_path)] if (gate and hcell and hcell_path.is_file()) else []
    gate_fmt = ["-g"] if gate else []

    try:
        _run([profile.tool_command(cfg, "calibre"), "-lvs", "-hier", "-turbo", str(threads)]
             + lvs_lists + [str(lvs_deck)], task, cfg, update)
    except ToolError as exc:
        detail = _lvs_source_detail(task)
        if detail:
            raise ToolError("%s | LVS report: %s" % (exc, detail)) from exc
        raise
    if not re.search(r"LVS completed\.\s+CORRECT\b", read_text(task / "logs" / "run.log"), re.I):
        raise ToolError("LVS failed; see lvs.report", tail_lines(task / "logs" / "run.log", 120))
    if not (task / "svdb").is_dir():
        raise ToolError("LVS did not produce svdb/")
    update(stage_status="done", stage_finished=now_iso(), progress=40)

    family_flag = "-xrc" if family == "t28" else "-xact"
    _stage(update, task, "phdb", 45)
    _run([profile.tool_command(cfg, "calibre"), family_flag, "-phdb"] + ext_xcell + ext_hcell
         + [str(pex_deck)], task, cfg, update)
    mode = ""
    if family == "t28":
        _stage(update, task, "pdb", 55)
        pdb_result = _run([profile.tool_command(cfg, "calibre"), family_flag, "-pdb", "-rcc"] + ext_xcell
                          + [str(pex_deck)], task, cfg, update)
        mode = _extraction_mode(_command_output(pdb_result))
        _stage(update, task, "format", 75)
        _run([profile.tool_command(cfg, "calibre"), family_flag, "-fmt", "-rcc"] + gate_fmt + ext_xcell
             + [str(pex_deck)], task, cfg, update)
    else:
        _stage(update, task, "extract", 60)
        ext_result = _run([profile.tool_command(cfg, "calibre"), family_flag, "-rcc", "-turbo", str(threads)]
                          + gate_fmt + ext_xcell + [str(pex_deck)], task, cfg, update)
        mode = _extraction_mode(_command_output(ext_result))
    return mode


def _apply_filters(deck, filters):
    """Insert opt-in LVS FILTER lines right after the deck's LVS REPORT line."""
    if not filters:
        return deck
    extra = []
    for entry in filters:
        if not isinstance(entry, str) or not re.fullmatch(r"[A-Za-z0-9_.]+ OPEN", entry.strip()):
            raise ToolError("lvs_filter entries must look like 'egncap OPEN'")
        extra.append("LVS FILTER " + entry.strip())
    out, done = [], False
    for line in deck.splitlines():
        out.append(line)
        if not done and re.match(r"[ \t]*LVS REPORT\b", line):
            out.extend(extra)
            done = True
    if not done:
        raise ToolError("Cannot inject lvs_filter: no LVS REPORT in deck")
    return chr(10).join(out) + chr(10)


def _run_gf22(task, cfg, update, tech, cell, threads, fmt, level, corner, temp=27, filters=None,
              lvs=None):
    settings = tech["settings"]
    _stage(update, task, "configure", 12)
    template = Path(settings["template"]).read_text(encoding="utf-8", errors="replace")
    deck = _gf22_deck(template, cell, settings["stack_dir"], corner, fmt, temp)
    deck = _apply_filters(deck, filters or [])
    if level == "gate":
        raise ToolError("GF22 deck has no gate-recognition switch; transistor level only")
    (task / "calibre.run").write_text(deck, encoding="utf-8")
    (task / "svdb").mkdir(exist_ok=True)
    env = {"TECHDIR_LVS": settings["techdir_lvs"], "TECHDIR_XACT": settings["techdir_xact"],
           "BEOL_STACK": settings["beol_stack"], "PKG_OPTION": settings["pkg_option"],
           "PEX_RUN": "TRUE", "STRESS": "TRUE", "CORNERROUNDING": "TRUE",
           "NWPROXIMITY": "TRUE", "CHK_PAR_NF": "TRUE",
           "NETLIST_PRE_LAYOUT_LOCAL": "TRUE", "MASK_STATEMENT": "svdb QUERY XACT"}
    if lvs:
        vc = lvsopts.gf22_env(lvs.get("virtual_connect"), lvs.get("names") or [])
        if vc:
            env["VIRTUAL_CONNECT"] = vc
    turbo = ("-turbo", str(threads)) if str(threads) != "1" else ()
    _stage(update, task, "lvs", 20)
    _run([profile.tool_command(cfg, "calibre"), "-lvs", "-hier", "-spice", "svdb/design.sp", *turbo, "calibre.run"],
         task, cfg, update, env=env)
    if not re.search(r"LVS completed\.\s+CORRECT\b", read_text(task / "logs" / "run.log"), re.I):
        raise ToolError("GF22 LVS failed; see lvs.report", tail_lines(task / "logs" / "run.log", 120))
    update(stage_status="done", stage_finished=now_iso(), progress=45)
    _stage(update, task, "extract", 55)
    _run([profile.tool_command(cfg, "calibre"), "-xact", "-rcc", "-corner", "all", *turbo, "calibre.run"],
         task, cfg, update, env=env)


def _resolve_output(task, cell, ext, *, from_root=False, suffixes=(), corner=None):
    """Resolve only deck-declared names and explicitly configured corner aliases."""
    task = Path(task)
    outdir = task / "out" if (task / "out").is_dir() else task
    root = task if from_root else outdir
    expected = root / ("%s.%s" % (cell, ext))
    if not isinstance(suffixes, (list, tuple)) or any(
            not isinstance(s, str) or not re.fullmatch(r"_[A-Za-z0-9_]+", s)
            for s in suffixes):
        raise ToolError("Invalid Calibre output suffixes for %s/%s" % (corner, ext))
    allowed = {expected, *(root / ("%s%s.%s" % (cell, s, ext)) for s in suffixes)}
    found = sorted(path for path in allowed if path.is_file())
    if len(found) != 1:
        if found:
            raise ToolError("Ambiguous Calibre output for %s/%s: %s" % (
                corner, ext, ", ".join(path.name for path in found)))
        raise ToolError("No declared Calibre output for %s/%s; expected %s; see logs/run.log" % (
            corner, ext, ", ".join(path.name for path in sorted(allowed))))
    output = found[0]
    if not output.stat().st_size:
        raise ToolError("Calibre output is empty: %s" % output.name)
    if ext == "spectre":
        # Preserve the emitted basename and directory: includes can reference
        # siblings with the same corner suffix by their original names.
        return output
    destination = outdir / expected.name
    if output != destination:
        if destination.exists():
            raise ToolError("Calibre output destination already exists: %s" % destination)
        output.rename(destination)
    return destination


def _tidy_lvs(task):
    """Move Calibre products that land in the cwd into lvs/."""
    task = Path(task)
    lvs = task / "lvs"
    lvs.mkdir(exist_ok=True)
    svdb = task / "svdb"
    if svdb.is_dir() and not (lvs / "svdb").exists():
        shutil.move(str(svdb), str(lvs / "svdb"))
    for pattern in ("calibre_erc.*", "lvs.report.ext", "lvs.report"):
        for path in task.glob(pattern):
            if path.is_file() and not (lvs / path.name).exists():
                shutil.move(str(path), str(lvs / path.name))


def run(job, cfg, update, tech_id):
    """Run one Calibre PEX job; stage names follow technologies.py."""
    tech = technology(cfg, tech_id)
    if not tech:
        raise ToolError("Unknown technology: %s" % tech_id)
    spec = job["spec"]
    fmt = spec.get("format") or tech["default_format"]
    level = spec.get("level") or tech["default_level"]
    threads = temperature.resolve_threads(spec.get("threads"), tech["default_threads"])
    task, gds, cdl, sub = _prepare(job, cfg, tech, update)
    cell = sub["name"]

    temp = temperature.resolve_temperature(spec.get("temp"), tech.get("default_temp", 27))
    lvs = lvsopts.resolve(spec, tech)
    flavor = backend_flavor(tech, tech_id)
    family = deck_family(tech, tech_id)
    corner = spec.get("corner") or tech["default_corner"]
    extraction_mode, xcell_hits, acknowledged, warnings = "", {}, False, []
    if flavor == "gf22":
        _run_gf22(task, cfg, update, tech, cell, threads, fmt, level,
                  corner, temp, spec.get("lvs_filter"), lvs)
    else:
        xcell, hcell = spec.get("xcell"), spec.get("hcell")
        acknowledged = spec.get("xcell_ack") == "continue"
        if level != "gate" and family in ("t28", "t12"):
            xcell_hits = xcell_hits_for(tech, cdl)
            if xcell_hits:
                summary = ", ".join("%s x%d" % (k, v) for k, v in sorted(xcell_hits.items()))
                if not acknowledged:
                    raise ToolError(
                        "transistor-level extraction keeps xcell-listed devices as compact "
                        "models while their layout is extracted again (%s); use --level gate "
                        "or --force to accept the bias" % summary)
                msg = ("transistor-level extraction keeps xcell-listed devices as compact "
                       "models while their layout is extracted again: %s" % summary)
                log.warn(msg)
                _log(task, "WARNING: " + msg)
                warnings.append(msg)
        if xcell_hits:
            update(xcell_hits=xcell_hits, xcell_ack="continue" if acknowledged else "")
        if warnings:
            update(warnings=list(warnings))
        _stage_tsmc(task, tech, cell, fmt, level, family, temp, corner, lvs,
                    xcell=xcell, hcell=hcell)
        extraction_mode = _run_tsmc(task, cfg, update, family, threads, fmt, level, hcell=hcell)

    _, ext = _netlist_format(fmt)
    # Site settings can declare verified aliases for a specific corner/format.
    # There is no built-in mapping without vendor output evidence.
    aliases = tech["settings"].get("output_suffixes", {})
    corner_aliases = aliases.get(corner, {}) if isinstance(aliases, dict) else None
    if not isinstance(corner_aliases, dict):
        raise ToolError("Invalid Calibre output_suffixes settings for %s" % corner)
    output = _resolve_output(task, cell, ext, from_root=flavor == "gf22",
                             suffixes=corner_aliases.get(fmt, ()), corner=corner)
    _tidy_lvs(task)
    report = paths.lvs_report(task, cell)
    outputs = {"netlist": str(output), "format": fmt, "level": level,
               "report": str(report) if report.is_file() else ""}
    if isinstance(extraction_mode, str) and extraction_mode:
        outputs["extraction_mode"] = extraction_mode
    if warnings:
        outputs["warnings"] = warnings
    if xcell_hits:
        outputs["xcell_hits"] = xcell_hits
        outputs["xcell_ack"] = "continue" if acknowledged else ""
    if (isinstance(extraction_mode, str) and extraction_mode
            and re.search(r"TRANSISTOR", extraction_mode, re.I) and level == "gate"):
        msg = "gate level requested but Calibre reported %s" % extraction_mode
        _log(task, "WARNING: " + msg)
        warnings.append(msg)
        outputs["warnings"] = warnings
    update(stage_status="done", stage_finished=now_iso(), progress=100,
           outputs=outputs, warnings=list(warnings))
    _log(task, "Extraction complete: %s (%d bytes, %s/%s)" %
         (output, output.stat().st_size, fmt, level))
