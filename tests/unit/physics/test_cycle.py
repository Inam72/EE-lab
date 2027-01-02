"""Coverage for offline simulation parsing and cycle analysis."""
from __future__ import annotations

import pathlib
import tempfile
import unittest

from eelab.physics.cycle.analyze import (
    _compare_values,
    _load_params_readonly,
    analyze,
    analyze_cycle,
)
from eelab.physics.cycle.sim_parser import SimResult, _parse_scalar, parse_sim_raw
from eelab.physics.patterns import recognize_topology


class TestSimulationParser(unittest.TestCase):
    def _write_raw(self, directory: pathlib.Path, text: str) -> pathlib.Path:
        path = directory / "sample.raw"
        path.write_text(text, encoding="utf-8")
        return path

    def test_parse_ac_raw_and_derive_cutoff(self) -> None:
        text = """Title: sample
Plotname: AC Analysis
Flags: complex
No. Variables: 3
No. Points: 2
Variables:
0 frequency frequency
1 V(in) voltage
2 V(out) voltage
Values:
0 10,0
1,0
1,0
1 100,0
1,0
0.5,-0.5
"""
        with tempfile.TemporaryDirectory() as tmp:
            result = parse_sim_raw(self._write_raw(pathlib.Path(tmp), text))

        self.assertTrue(result.is_complex)
        self.assertEqual(result.plotname, "AC Analysis")
        self.assertEqual(result.variables, ["frequency", "V(in)", "V(out)"])
        self.assertEqual(len(result.rows), 2)
        self.assertAlmostEqual(result.derived["fc_hz"], 100.0)
        lint_data = result.to_lint_dict()
        self.assertEqual(lint_data["node_voltages"]["in"], 1.0)
        self.assertEqual(lint_data["node_voltages"]["out"], 1.0)

    def test_cutoff_interpolates_between_points_and_uses_named_output(self) -> None:
        text = """Plotname: AC Analysis
Flags: complex
No. Variables: 3
Variables:
0 frequency frequency
1 V(in) voltage
2 V(filtered) voltage
Values:
0 10,0
1,0
1,0
1 100,0
1,0
0.5,0
"""
        with tempfile.TemporaryDirectory() as tmp:
            result = parse_sim_raw(
                self._write_raw(pathlib.Path(tmp), text),
                out_node="filtered",
            )

        self.assertGreater(result.derived["fc_hz"], 10.0)
        self.assertLess(result.derived["fc_hz"], 100.0)

    def test_cutoff_uses_default_output_and_handles_zero_input(self) -> None:
        text = """Plotname: AC Analysis
Flags: complex
No. Variables: 3
Variables:
0 frequency frequency
1 V(in) voltage
2 V(out) voltage
Values:
0 42,0
0,0
0.7,0
"""
        with tempfile.TemporaryDirectory() as tmp:
            result = parse_sim_raw(self._write_raw(pathlib.Path(tmp), text))

        self.assertEqual(result.derived["fc_hz"], 42.0)

    def test_missing_cutoff_inputs_and_zero_peak(self) -> None:
        missing_output = """Plotname: AC Analysis
Flags: complex
No. Variables: 2
Variables:
0 frequency frequency
1 V(in) voltage
Values:
0 10,0
1,0
"""
        zero_peak = """Plotname: AC Analysis
Flags: complex
No. Variables: 2
Variables:
0 frequency frequency
1 V(out) voltage
Values:
0 10,0
0,0
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            self.assertNotIn("fc_hz", parse_sim_raw(self._write_raw(root, missing_output)).derived)
            self.assertNotIn("fc_hz", parse_sim_raw(self._write_raw(root, zero_peak)).derived)

    def test_non_ac_real_data_and_scalar_parsing(self) -> None:
        text = """Plotname: Operating Point
Flags: real
No. Variables: 2
Variables:
0 V(out) voltage
1 I(R1) current
Values:
0 5.0
0.001
"""
        with tempfile.TemporaryDirectory() as tmp:
            result = parse_sim_raw(self._write_raw(pathlib.Path(tmp), text))

        self.assertEqual(result.rows, [[5.0, 0.001]])
        self.assertEqual(result.to_lint_dict()["branch_currents"]["r1"], 0.001)
        self.assertNotIn("fc_hz", result.derived)
        self.assertEqual(_parse_scalar("1.25,9", False), 1.25)
        self.assertEqual(_parse_scalar("1.25,9", True), complex(1.25, 9.0))

    def test_missing_file_raises_and_sim_result_flattens_derived_data(self) -> None:
        with self.assertRaises(FileNotFoundError):
            parse_sim_raw("missing.raw")

        result = SimResult(
            plotname="op",
            is_complex=False,
            variables=["V(out)", "I(R1)"],
            rows=[[3.3, 0.01]],
            source_path="fixture.raw",
            derived={"power_w": 0.033},
        )
        flattened = result.to_lint_dict()
        self.assertEqual(flattened["power_w"], 0.033)
        self.assertEqual(flattened["node_voltages"], {"out": 3.3})
        self.assertEqual(flattened["branch_currents"], {"r1": 0.01})


class TestCycleAnalysis(unittest.TestCase):
    def _raw_path(self, directory: pathlib.Path, cutoff_hz: float) -> pathlib.Path:
        text = f"""Plotname: AC Analysis
Flags: complex
No. Variables: 3
Variables:
0 frequency frequency
1 V(in) voltage
2 V(out) voltage
Values:
0 {cutoff_hz},0
1,0
0.70710678,0
"""
        path = directory / "cycle.raw"
        path.write_text(text, encoding="utf-8")
        return path

    def test_legacy_analyze_converts_metrics_and_reports_validity(self) -> None:
        valid = analyze({"node_count": "3", "edge_count": 2.0})
        self.assertEqual((valid.node_count, valid.edge_count, valid.ok), (3, 2, True))
        self.assertEqual(valid.summary, "nodes=3,edges=2,ok=True")

        invalid = analyze({"node_count": -1, "edge_count": None})
        self.assertEqual(invalid.node_count, -1)
        self.assertEqual(invalid.edge_count, 0)
        self.assertFalse(invalid.ok)

    def test_parameter_merge_is_read_only_and_missing_path_is_explicit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            params_path = pathlib.Path(tmp) / "params.toml"
            params_path.write_text("rel_tol = 0.1\nname = 'file'\n", encoding="utf-8")
            original = {"rel_tol": 0.2}
            self.assertEqual(
                _load_params_readonly(original, params_path),
                {"rel_tol": 0.2, "name": "file"},
            )
            self.assertEqual(original, {"rel_tol": 0.2})
            with self.assertRaises(FileNotFoundError):
                _load_params_readonly(None, pathlib.Path(tmp) / "absent.toml")

    def test_value_comparison_checks_cutoff_and_output_node(self) -> None:
        pattern = recognize_topology(
            "V1 in 0 DC 12\nR1 in out 10k\nR2 out 0 10k\n.end\n"
        )
        assert pattern is not None
        mismatches = _compare_values(
            pattern,
            {"fc_hz": 200.0, "node_voltages": {"out": 4.0}},
            rel_tol=0.05,
        )
        self.assertEqual([item["metric"] for item in mismatches], ["v(out)"])
        self.assertEqual(_compare_values(None, {"fc_hz": 1.0}, rel_tol=0.05), [])

    def test_cycle_reports_consistent_inconsistent_and_unclassified(self) -> None:
        netlist = "V1 in 0 AC 1\nR1 in out 10k\nC1 out 0 100n\n.ac dec 20 1 100k\n.end\n"
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            consistent = analyze_cycle(netlist, self._raw_path(root, 159.154943))
            inconsistent = analyze_cycle(netlist, self._raw_path(root, 400.0))
            unclassified = analyze_cycle("R1 a b 1k\n.end\n", self._raw_path(root, 10.0))

        self.assertEqual(consistent.verdict, "consistent")
        self.assertEqual(inconsistent.verdict, "inconsistent")
        self.assertTrue(inconsistent.discrepancies)
        self.assertIsNone(unclassified.pattern_name)
        self.assertEqual(unclassified.verdict, "consistent")
        self.assertEqual(
            unclassified.assumptions,
            ["No canonical linear topology recognized."],
        )

    def test_nonlinear_topology_is_explicitly_unverifiable(self) -> None:
        netlist = """Vin vin 0 DC 12
M1 vin gate sw sw NMOS
D1 0 sw SCHOTTKY
L1 sw out 10u
C1 out 0 22u
Rload out 0 5
.end
"""
        with tempfile.TemporaryDirectory() as tmp:
            report = analyze_cycle(netlist, self._raw_path(pathlib.Path(tmp), 10.0))

        self.assertEqual(report.verdict, "unverifiable_nonlinear")
        self.assertTrue(any("nonlinear" in note for note in report.notes))


if __name__ == "__main__":
    unittest.main()
