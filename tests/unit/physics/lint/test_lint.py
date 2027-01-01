"""Unit tests for lint rules: pass, fail, and boundary fixtures per rule."""
from __future__ import annotations

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[4]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from eelab.physics.lint import list_rules, run_lint
from eelab.physics.patterns import recognize_topology


def _severities(report_dict: dict, rule_id: str) -> list[str]:
    return [f["severity"] for f in report_dict["findings"] if f["rule_id"] == rule_id]


class TestLintRules(unittest.TestCase):
    def test_registry_has_rules_and_references(self) -> None:
        self.assertGreaterEqual(len(list_rules()), 8)

    def test_abs_max_voltage_pass_boundary_fail(self) -> None:
        ds = {"LM358": {"limits": {"Vcc_max": {"value": 32.0, "unit": "V", "page": 2}}}}
        # Pass (12V <= 80% of 32V = 25.6V)
        r_pass = run_lint({"node_voltages": {"vcc": 12.0}}, None, {"part": "LM358"}, ds).to_dict()
        self.assertEqual(_severities(r_pass, "abs_max_voltage"), [])
        # Boundary (28V > 25.6V and <= 32V -> warn)
        r_warn = run_lint({"node_voltages": {"vcc": 28.0}}, None, {"part": "LM358"}, ds).to_dict()
        self.assertEqual(_severities(r_warn, "abs_max_voltage"), ["warn"])
        # Fail (36V > 32V -> fail with datasheet page ref)
        r_fail = run_lint({"node_voltages": {"vcc": 36.0}}, None, {"part": "LM358"}, ds).to_dict()
        self.assertEqual(_severities(r_fail, "abs_max_voltage"), ["fail"])
        finding = [f for f in r_fail["findings"] if f["rule_id"] == "abs_max_voltage"][0]
        self.assertIn("p.2", finding["reference"])

    def test_abs_max_current_pass_boundary_fail(self) -> None:
        ds = {"2N3904": {"limits": {"Ic_max": {"value": 0.2, "unit": "A", "page": 2}}}}
        self.assertEqual(_severities(run_lint({"branch_currents": {"ic": 0.05}}, None, {"part": "2N3904"}, ds).to_dict(), "abs_max_current"), [])
        self.assertEqual(_severities(run_lint({"branch_currents": {"ic": 0.18}}, None, {"part": "2N3904"}, ds).to_dict(), "abs_max_current"), ["warn"])
        self.assertEqual(_severities(run_lint({"branch_currents": {"ic": 0.25}}, None, {"part": "2N3904"}, ds).to_dict(), "abs_max_current"), ["fail"])

    def test_rc_cutoff_mismatch_pass_boundary_fail(self) -> None:
        pat = recognize_topology("V1 in 0 AC 1\nR1 in out 10k\nC1 out 0 100n\n.end\n")
        assert pat is not None
        self.assertEqual(_severities(run_lint({"fc_hz": 159.0}, pat, {}, {}).to_dict(), "rc_cutoff_mismatch"), [])
        self.assertEqual(_severities(run_lint({"fc_hz": 170.0}, pat, {}, {}).to_dict(), "rc_cutoff_mismatch"), ["warn"])
        self.assertEqual(_severities(run_lint({"fc_hz": 250.0}, pat, {}, {}).to_dict(), "rc_cutoff_mismatch"), ["fail"])

    def test_led_overcurrent_pass_boundary_fail(self) -> None:
        pat = recognize_topology("V1 in 0 DC 5\nR1 in a 330\nD1 a 0 LED\n.end\n")
        assert pat is not None
        self.assertEqual(_severities(run_lint({"branch_currents": {"i_led": 0.010}}, pat, {"i_led_max_a": 0.020}, {}).to_dict(), "led_overcurrent"), [])
        self.assertEqual(_severities(run_lint({"branch_currents": {"i_led": 0.018}}, pat, {"i_led_max_a": 0.020}, {}).to_dict(), "led_overcurrent"), ["warn"])
        self.assertEqual(_severities(run_lint({"branch_currents": {"i_led": 0.030}}, pat, {"i_led_max_a": 0.020}, {}).to_dict(), "led_overcurrent"), ["fail"])

    def test_opamp_rail_clipping_pass_boundary_fail(self) -> None:
        self.assertEqual(_severities(run_lint({"vout_pk": 3.0}, None, {"v_rail": 5.0}, {}).to_dict(), "opamp_rail_clipping"), [])
        self.assertEqual(_severities(run_lint({"vout_pk": 4.6}, None, {"v_rail": 5.0}, {}).to_dict(), "opamp_rail_clipping"), ["warn"])
        self.assertEqual(_severities(run_lint({"vout_pk": 5.2}, None, {"v_rail": 5.0}, {}).to_dict(), "opamp_rail_clipping"), ["fail"])

    def test_thermal_junction_limit_pass_boundary_fail(self) -> None:
        params = {"ta_c": 25.0, "rth_ja": 120.0, "tj_max_c": 150.0}
        # Pd=0.5 -> Tj=85C (pass)
        self.assertEqual(_severities(run_lint({"power_w": 0.5}, None, params, {}).to_dict(), "thermal_junction_limit"), [])
        # Pd=0.9 -> Tj=133C (warn: > 125C derated)
        self.assertEqual(_severities(run_lint({"power_w": 0.9}, None, params, {}).to_dict(), "thermal_junction_limit"), ["warn"])
        # Pd=1.2 -> Tj=169C (fail: > 150C)
        self.assertEqual(_severities(run_lint({"power_w": 1.2}, None, params, {}).to_dict(), "thermal_junction_limit"), ["fail"])

    def test_nyquist_aliasing_pass_boundary_fail(self) -> None:
        self.assertEqual(_severities(run_lint({"f_signal_hz": 1000.0}, None, {"f_sample_hz": 10000.0}, {}).to_dict(), "nyquist_aliasing"), [])
        self.assertEqual(_severities(run_lint({"f_signal_hz": 4500.0}, None, {"f_sample_hz": 10000.0}, {}).to_dict(), "nyquist_aliasing"), ["warn"])
        self.assertEqual(_severities(run_lint({"f_signal_hz": 6000.0}, None, {"f_sample_hz": 10000.0}, {}).to_dict(), "nyquist_aliasing"), ["fail"])

    def test_phase_margin_pass_boundary_fail(self) -> None:
        self.assertEqual(_severities(run_lint({"phase_margin_deg": 60.0}, None, {}, {}).to_dict(), "phase_margin_stability"), [])
        self.assertEqual(_severities(run_lint({"phase_margin_deg": 35.0}, None, {}, {}).to_dict(), "phase_margin_stability"), ["warn"])
        self.assertEqual(_severities(run_lint({"phase_margin_deg": 10.0}, None, {}, {}).to_dict(), "phase_margin_stability"), ["fail"])

    def test_cap_voltage_derating_pass_boundary_fail(self) -> None:
        params = {"cap_v_rating": 16.0}
        self.assertEqual(_severities(run_lint({"cap_voltage": 8.0}, None, params, {}).to_dict(), "capacitor_voltage_derating"), [])
        self.assertEqual(_severities(run_lint({"cap_voltage": 14.0}, None, params, {}).to_dict(), "capacitor_voltage_derating"), ["warn"])
        self.assertEqual(_severities(run_lint({"cap_voltage": 18.0}, None, params, {}).to_dict(), "capacitor_voltage_derating"), ["fail"])


if __name__ == "__main__":
    unittest.main()
