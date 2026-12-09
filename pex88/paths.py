"""Task-directory layout helpers.

Layout v2 (T28/T12, from v0.6.32)::

    <task>/in/          GDS + CDL
    <task>/pdk/         PDK rule files, DFM, mappings
    <task>/decks/       lvs.deck, pex.deck
    <task>/lvs/         svdb/, lvs.report, calibre_erc.*
    <task>/out/         extracted netlist
    <task>/reduction/   plans and reduced netlists
    <task>/logs/        run.log (gzip after success)

Legacy jobs keep every file at the task root.  ``decks/`` exists only in v2
jobs, so its presence is the layout marker.
"""

from pathlib import Path


def is_v2(task):
    return (Path(task) / "decks").is_dir()


def deck(task, name):
    """Path of lvs.deck / pex.deck, preferring the v2 decks/ directory."""
    task = Path(task)
    candidate = task / "decks" / name
    if candidate.is_file() or is_v2(task):
        return candidate
    return task / name


def lvs_report(task, cell=""):
    """Existing LVS report, falling back to the expected v2/legacy path."""
    task = Path(task)
    candidates = [task / "lvs" / "lvs.report", task / "lvs.report"]
    if cell:
        candidates += [task / "lvs" / ("%s.lvs.report" % cell),
                       task / ("%s.lvs.report" % cell)]
    for path in candidates:
        if path.is_file():
            return path
    return task / "lvs" / "lvs.report" if is_v2(task) else task / "lvs.report"


def svdb(task):
    task = Path(task)
    candidate = task / "lvs" / "svdb"
    if candidate.exists():
        return candidate
    if (task / "svdb").exists():
        return task / "svdb"
    return candidate if is_v2(task) else task / "svdb"


def netlist(task, cell, ext):
    """Extracted netlist path; v2 keeps it in out/."""
    task = Path(task)
    return task / "out" / ("%s.%s" % (cell, ext)) if is_v2(task) else task / ("%s.%s" % (cell, ext))


def output_dir(task):
    return Path(task) / "out" if is_v2(task) else Path(task)


def logs(task):
    return Path(task) / "logs" / "run.log"
