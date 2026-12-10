"""Structural comparison of DSPF netlists."""

import io
import unittest
from unittest import mock

from pex88 import netcompare
from pex88.util import ToolError

NETLIST_A = """*|DSPF 1.5
*|DESIGN inv
*|NET A 0.1f
*|P (IN B 0.0 0 0)
*|I (A:g X1 g B 0.0 0 0)
R1 A N1 10
R2 N1 B 20
Cg_1 A VSS 0.05f
Cg_2 N1 VSS 0.06f
C1 A N1 0.01f
Cgt A 0.007f
*|NET B 0.2f
*|P (OUT B 0.0 0 0)
*|I (B:d X1 d B 0.0 0 0)
R3 B B:1 5
"""

# Same circuit: every net and element renamed, order reversed.
NETLIST_B = """*|DSPF 1.5
*|DESIGN inv
*|NET OUT 0.2f
*|P (OUT B 0.0 0 0)
*|I (OUT:d X9 d B 0.0 0 0)
R30 OUT OUT:1 5
*|NET IN 0.1f
*|P (IN B 0.0 0 0)
*|I (IN:g X9 g B 0.0 0 0)
C1 IN MID 0.01f
Cgt IN 0.007f
CgB MID VSS 0.06f
CgA IN VSS 0.05f
R20 MID OUT 20
R10 IN MID 10
"""


def write(text):
    # The test-local open adapter returns a fresh stream for each parse.
    return text


class InMemoryDspf(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.object(netcompare, "open", lambda text, *a, **kw: io.StringIO(text), create=True)
        patch.start()
        self.addCleanup(patch.stop)


class Parse(InMemoryDspf):
    def test_values_and_suffixes(self):
        self.assertAlmostEqual(netcompare.parse_value("0.0409378f"), 4.09378e-17)
        self.assertAlmostEqual(netcompare.parse_value("2080.77"), 2080.77)
        self.assertAlmostEqual(netcompare.parse_value("1e3"), 1000.0)
        for text, expected in (("1p", 1e-12), ("2n", 2e-9), ("3u", 3e-6)):
            with self.subTest(text=text):
                self.assertAlmostEqual(netcompare.parse_value(text), expected)
        with self.assertRaises(ToolError):
            netcompare.parse_value("abc")

    def test_netlist_is_read(self):
        nl = netcompare.parse(write(NETLIST_A))
        self.assertEqual(sorted(nl.nets), ["A", "B"])
        self.assertEqual(len(nl.resistors), 3)
        self.assertEqual(len(nl.caps), 4)
        self.assertEqual(len(nl.devices), 2)
        self.assertEqual(nl.pins["A"], ["IN"])

    def test_non_netlist_is_rejected(self):
        with self.assertRaises(ToolError):
            netcompare.parse(write("*|DSPF 1.5\n*|DESIGN x\n"))


class Compare(InMemoryDspf):
    def test_renamed_copy_is_equivalent(self):
        report = netcompare.compare(write(NETLIST_A), write(NETLIST_B))
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["nets_matched"], report["nets_total"])
        self.assertTrue(report["resistors_match"])
        self.assertTrue(report["ground_caps_match"])

    def test_self_comparison(self):
        path = write(NETLIST_A)
        self.assertTrue(netcompare.compare(path, path)["ok"])

    def test_changed_resistor_is_reported(self):
        changed = NETLIST_A.replace("R2 N1 B 20", "R2 N1 B 40")
        report = netcompare.compare(write(NETLIST_A), write(changed))
        self.assertFalse(report["ok"])
        self.assertFalse(report["resistors_match"])

    def test_changed_ground_cap_is_reported(self):
        changed = NETLIST_A.replace("Cgt A 0.007f", "Cgt A 0.009f")
        report = netcompare.compare(write(NETLIST_A), write(changed))
        self.assertFalse(report["ok"])
        self.assertFalse(report["ground_caps_match"])

    def test_changed_coupling_cap_is_reported(self):
        changed = NETLIST_A.replace("C1 A N1 0.01f", "C1 A N1 0.02f")
        report = netcompare.compare(write(NETLIST_A), write(changed))
        self.assertFalse(report["ok"])
        self.assertFalse(report["coupling_caps_match"])

    def test_unanchored_coupling_component_change_is_reported(self):
        before = "*|DSPF 1.5\n*|DESIGN x\n*|NET A 1f\n*|NET B 1f\nC1 A B 1p\n"
        after = before.replace("1p", "2p")
        report = netcompare.compare(write(before), write(after))
        self.assertFalse(report["ok"])
        self.assertFalse(report["coupling_caps_match"])

    def test_identical_unanchored_component_has_insufficient_evidence(self):
        source = '*|NET A 1f\nC1 detached1 detached2 1p\n'
        report = netcompare.compare(source, source)
        self.assertFalse(report["ok"])
        self.assertEqual(report["status"], "insufficient_evidence")
        self.assertEqual(report["unanchored_nodes"], {"a": 2, "b": 2})

    def test_equivalent_units_and_standard_cap_record(self):
        before = '*|NET A 2n\n*|CAP (1 A detached 1000p)\n'
        after = '*|NET A 2000p\nC1 A floating 1nf\n'
        result = netcompare.compare(before, after)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["node_coverage"], {"a": 2, "b": 2})
        self.assertFalse(netcompare.compare(before, after.replace("1nf", "1pf"))["ok"])

    def test_small_noise_is_inside_tolerance(self):
        # 4 significant digits: 20 and 20.002 land in the same bucket.
        noisy = NETLIST_A.replace("R2 N1 B 20", "R2 N1 B 20.002")
        self.assertTrue(netcompare.compare(write(NETLIST_A), write(noisy))["ok"])

    def test_extra_net_is_reported(self):
        extra = NETLIST_B.replace("*|NET OUT 0.2f",
                                  "*|NET SPARE 0.0f\n*|NET OUT 0.2f")
        report = netcompare.compare(write(NETLIST_A), write(extra))
        self.assertFalse(report["ok"])
        self.assertEqual(report["nets_unmatched_b"], 1)


    def test_diff_lists_name_the_unmatched_nets(self):
        extra = NETLIST_B.replace("*|NET OUT 0.2f",
                                  "*|NET SPARE 0.0f" + chr(10) + "*|NET OUT 0.2f")
        report = netcompare.compare(write(NETLIST_A), write(extra))
        self.assertEqual(report["only_a"], [])
        self.assertEqual(report["only_b"], ["SPARE"])

    def test_identical_netlists_have_empty_diff_lists(self):
        report = netcompare.compare(write(NETLIST_A), write(NETLIST_A))
        self.assertEqual(report["only_a"], [])
        self.assertEqual(report["only_b"], [])

class Mapping(InMemoryDspf):
    def test_rename_map_is_suggested(self):
        report, rename = netcompare.mapping(write(NETLIST_A), write(NETLIST_B))
        self.assertTrue(report["ok"])
        self.assertEqual(rename.get("A"), "IN")
        self.assertEqual(rename.get("B"), "OUT")
        self.assertEqual(rename.get("N1"), "MID")

    def test_mapping_on_different_files_returns_nothing(self):
        changed = NETLIST_A.replace("R2 N1 B 20", "R2 N1 B 40")
        report, rename = netcompare.mapping(write(NETLIST_A), write(changed))
        self.assertFalse(report["ok"])
        self.assertEqual(rename, {})


if __name__ == "__main__":
    unittest.main()
