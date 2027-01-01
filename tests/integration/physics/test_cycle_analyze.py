"""Integration tests for physics/cycle/analyze.py (cross-validation & honesty rule)."""
from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[3]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from eelab.physics.cycle.analyze import analyze_cycle
from eelab.physics.datasheets import DatasheetDB

CIRCUITS_DIR = ROOT / "tests" / "fixtures" / "circuits"
DS_DIR = ROOT / "tests" / "fixtures" / "datasheets"


class TestCycleAnalyze(unittest.TestCase):
    def test_rc_lowpass_consistent_cross_validation(self) -> None:
        netlist = (CIRCUITS_DIR / "rc_lowpass.cir").read_text(encoding="utf-8")
        report = analyze_cycle(
            netlist=netlist,
            sim_raw_path=CIRCUITS_DIR / "rc_lowpass.ac.raw",
            params={},
            datasheets={},
        )
        self.assertEqual(report.verdict, "consistent")
        self.assertEqual(report.pattern_name, "rc_lowpass")
        self.assertIn("fc_hz", report.analytic)
        self.assertIn("fc_hz", report.simulated)
        self.assertAlmostEqual(report.analytic["fc_hz"], 159.154943, places=2)
        self.assertAlmostEqual(report.simulated["fc_hz"], 159.154943, places=2)
        self.assertTrue(report.assumptions)
        self.assertTrue(report.validity_range)
        self.assertEqual(report.lint.fail_count, 0)

    def test_voltage_divider_consistent(self) -> None:
        netlist = (CIRCUITS_DIR / "voltage_divider.cir").read_text(encoding="utf-8")
        report = analyze_cycle(
            netlist=netlist,
            sim_raw_path=CIRCUITS_DIR / "voltage_divider.op.raw",
            params={},
            datasheets={},
        )
        self.assertEqual(report.verdict, "consistent")
        self.assertAlmostEqual(report.analytic["vout_v"], 5.0, places=6)
        self.assertAlmostEqual(report.simulated["node_voltages"]["out"], 5.0, places=6)

    def test_rc_lowpass_inconsistent_reports_both_without_preferring(self) -> None:
        # Modified netlist claims 20k (fc=79.58Hz), while raw sim output came from 10k (fc=159.15Hz)
        netlist = "V1 in 0 AC 1\nR1 in out 20k\nC1 out 0 100n\n.end\n"
        report = analyze_cycle(
            netlist=netlist,
            sim_raw_path=CIRCUITS_DIR / "rc_lowpass.ac.raw",
            params={},
            datasheets={},
        )
        self.assertEqual(report.verdict, "inconsistent")
        # Honesty rule: BOTH analytic and simulated values MUST be present in report
        self.assertAlmostEqual(report.analytic["fc_hz"], 79.57747, places=2)
        self.assertAlmostEqual(report.simulated["fc_hz"], 159.15494, places=2)
        self.assertGreater(report.lint.fail_count, 0)
        d = report.to_dict()
        self.assertNotIn("preferred", d)

    def test_nonlinear_circuit_marked_unverifiable_nonlinear(self) -> None:
        netlist = (CIRCUITS_DIR / "common_emitter.cir").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            db = DatasheetDB(pathlib.Path(tmp) / "datasheets.db")
            try:
                ext = db.index_pdf(DS_DIR / "2N3904.pdf")
                db.confirm_extraction(ext)
                card = db.datasheet_lookup("2N3904")
                assert card is not None
                report = analyze_cycle(
                    netlist=netlist,
                    sim_raw_path=CIRCUITS_DIR / "voltage_divider.op.raw",
                    params={"part": "2N3904"},
                    datasheets={"2N3904": card},
                )
                self.assertEqual(report.verdict, "unverifiable_nonlinear")
                self.assertTrue(report.assumptions)
                self.assertIn("analytic", report.to_dict())
                self.assertIn("simulated", report.to_dict())
            finally:
                db.close()

    def test_reads_params_toml_readonly(self) -> None:
        netlist = (CIRCUITS_DIR / "rc_lowpass.cir").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp) / "params.toml"
            p.write_text('part = "LM358"\nrel_tol = 0.05\n', encoding="utf-8")
            report = analyze_cycle(
                netlist=netlist,
                sim_raw_path=CIRCUITS_DIR / "rc_lowpass.ac.raw",
                params_toml_path=p,
                datasheets={},
            )
            self.assertEqual(report.verdict, "consistent")


if __name__ == "__main__":
    unittest.main()
