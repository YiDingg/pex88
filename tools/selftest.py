#!/usr/bin/env python3
"""Regression checks for the PEX88 problem library and details ordering.

Runs offline: no EDA tools, no network, no shared KB writes.
Usage: python3 tools/selftest.py
"""

import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pex88 import kb                     # noqa: E402
from pex88.details import STEP_ORDER, build_details   # noqa: E402
from pex88.config import CORNER_LABELS, CORNER_CHOICES  # noqa: E402
from pex88.cdl import (detect_power_info, detect_power_nets,  # noqa: E402
                       normalize_net_name, parse_deck_supplies, parse_globals)
from pex88.views import default_view_name  # noqa: E402

CASES = [
    ("strmout: Cells: 0\nstrmout did not produce GDS: /x.gds\n", "prepare",
     "empty_gds_schematic_view"),
    ("Nothing in source\nINCORRECT NETS\n", "lvs", "empty_cdl"),
    ("0 on net: 0\nINCORRECT PORTS ... 2VDD\n", "lvs", "numeric_pin_name"),
    ("cds.lib not found: /tmp/x\n", "prepare", "cdslib_missing"),
    ("Command failed (exit=4): /opt/tools/mentor/calibre ...\n", "lvs",
     "calibre_nonzero_exit"),
    ("a brand new failure 12345\n", "lvs", "unknown"),
]


def _job(task, text, stage):
    (task / "logs").mkdir(parents=True, exist_ok=True)
    (task / "logs" / "run.log").write_text(text, encoding="utf-8")
    return {
        "id": "selftest", "status": "failed", "stage": stage,
        "task_dir": str(task), "cell": "mycell", "error": text.strip().splitlines()[0],
        "spec": {"cell": "mycell", "corner": "nominal", "temp": 27, "threads": 8},
    }


DECK = """VARIABLE POWER_NAMES "VDD" "DVDD" "?VDD?" "VCC" "?VCC?" "PI"
VARIABLE GROUND_NAMES "VSS" "?VSS?" "GND" "?GND?" "sub!" "VSSI" "VSSO"
LVS POWER NAME POWER_NAMES
LVS GROUND NAME GROUND_NAMES
"""


def _power_cases(base):
    deck = base / "45spclo.lvs.cal"
    deck.write_text(DECK, encoding="utf-8")
    cfg = {"lvs_deck": str(deck)}
    cases = [
        ("real cell", ["0", "GH", "GL", "GND", "SUB", "VDD", "VOUT"],
         ["GND", "SUB", "VDD"]),
        ("name families", ["VDD", "VSS", "CORE_VDD", "IOVDD", "VCCIO", "VDD1P8"],
         ["VDD", "VSS", "CORE_VDD", "IOVDD", "VCCIO", "VDD1P8"]),
        ("bus pins", ["VDD<0>", "VDD<1>", "VSS<0>"],
         ["VDD<0>", "VDD<1>", "VSS<0>"]),
        ("global bang", ["VDD!", "VSS!", "OUT"], ["VDD!", "VSS!"]),
        ("no phantom", ["CLK", "OUT"], []),
        ("suspects", ["2VDD", "VDD_OK", "VDD_EN", "GND_DET"], []),
    ]
    failures = 0
    for label, pins, expected in cases:
        got = detect_power_nets(pins, cfg)
        if got == expected:
            print("PASS power %s: %s" % (label, got))
        else:
            print("FAIL power %s: expected %s, got %s" % (label, expected, got))
            failures += 1

    info = detect_power_info(["2VDD", "VDD_OK", "VDD_EN", "GND_DET"], cfg)
    suspects = [c["name"] for c in info["candidates"] if c["suspect"]]
    if suspects == ["2VDD", "VDD_OK", "VDD_EN", "GND_DET"]:
        print("PASS power suspects flagged: %s" % suspects)
    else:
        print("FAIL power suspects: %r" % suspects)
        failures += 1

    info = detect_power_info(["VDD", "AVDD_X"], {"lvs_deck": str(deck),
                                                 "power_aliases": ["AVDD_X"]})
    if info["nets"] == ["VDD", "AVDD_X"]:
        print("PASS power alias")
    else:
        print("FAIL power alias: %r" % info["nets"])
        failures += 1

    info = detect_power_info(["VDD", "VDD_OK"], {"lvs_deck": str(deck),
                                                 "power_excludes": ["VDD_OK"]})
    if info["nets"] == ["VDD"]:
        print("PASS power exclude")
    else:
        print("FAIL power exclude: %r" % info["nets"])
        failures += 1

    parsed = parse_deck_supplies(deck)
    if "?VDD?" in parsed["power"] and "sub!" in parsed["ground"]:
        print("PASS deck supplies: %d power, %d ground" %
              (len(parsed["power"]), len(parsed["ground"])))
    else:
        print("FAIL deck supplies: %r" % parsed)
        failures += 1

    cdl = base / "globals.cdl"
    cdl.write_text(".GLOBAL VDD! VSS!\n.SUBCKT x A B\n", encoding="utf-8")
    if parse_globals(cdl) == ["VDD!", "VSS!"]:
        print("PASS parse globals")
    else:
        print("FAIL parse globals")
        failures += 1

    if normalize_net_name("A/B/VDD<3:0>") == "VDD":
        print("PASS normalize name")
    else:
        print("FAIL normalize name: %r" % normalize_net_name("A/B/VDD<3:0>"))
        failures += 1
    return failures


def _view_name_cases():
    cases = [
        (("gf45", "dspf", "transistor", "nominal", 27), "pex88_dspf_nominal_p27C"),
        (("gf45", "dspf", "transistor", "nominal", -40), "pex88_dspf_nominal_n40C"),
        (("gf45", "dspf", "transistor", "FuncCmax", 125), "pex88_dspf_FuncCmax_p125C"),
        (("gf45", "dspf", "transistor", "nominal", 0), "pex88_dspf_nominal_p0C"),
        (("gf45", "dspf", "transistor", "nominal", "27"), "pex88_dspf_nominal_p27C"),
        (("t28", "dspf", "transistor", None, None), "pex88_dspf_tran_p27C"),
        (("t12", "calibreview", "gate", None, 27), "pex88_calibre_gate_p27C"),
        (("t12", "spectre", "transistor", None, 80), "pex88_spectre_tran_p80C"),
        (("gf22", "dspf", "gate", None, 27), "pex88_dspf_gate_p27C"),
    ]
    failures = 0
    for args, expected in cases:
        got = default_view_name(*args)
        if got == expected:
            print("PASS view name %s -> %s" % (args, got))
        else:
            print("FAIL view name %s: expected %s, got %s" % (args, expected, got))
            failures += 1
    return failures


def main():
    base = Path(tempfile.mkdtemp(prefix="pex88_selftest_"))
    cfg = {"kb_dir": str(base), "kb_report": False}
    failures = 0

    data, path = kb.load_kb(cfg)
    version = str(data.get("version", ""))
    if version.count(".") != 2:
        print("FAIL kb version is not three-part: %r (%s)" % (version, path))
        failures += 1
    else:
        print("PASS kb version %s, %d causes" % (version, len(data.get("causes", []))))

    for i, (text, stage, expected) in enumerate(CASES, 1):
        job = _job(base / ("case%d" % i), text, stage)
        got = kb.diagnose(job, cfg)["cause_id"]
        if got == expected:
            print("PASS case %d -> %s" % (i, got))
        else:
            print("FAIL case %d: expected %s, got %s" % (i, expected, got))
            failures += 1

    job = _job(base / "steps", "Nothing in source\n", "lvs")
    job["diagnosis"] = {"cause_id": "empty_cdl", "cause_title": "t", "fix": [],
                        "excerpt": "", "kb_version": version}
    details = build_details(job, {})
    order = [step["id"] for step in details["steps"]]
    if order == STEP_ORDER and order[0] == "setup":
        print("PASS step order: %s" % order)
    else:
        print("FAIL step order: %s" % order)
        failures += 1

    if len(CORNER_LABELS) == len(CORNER_CHOICES) - 1 and "nominal" not in CORNER_LABELS:
        print("PASS corner labels: %d" % len(CORNER_LABELS))
    else:
        print("FAIL corner labels: %r" % CORNER_LABELS)
        failures += 1

    failures += _power_cases(base)
    failures += _view_name_cases()

    if failures:
        print("selftest FAILED (%d)" % failures)
        return 1
    print("selftest OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
