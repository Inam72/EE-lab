"""Unit tests for SPICE netlist topology recognition (positive + negative fixtures)."""
from __future__ import annotations

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[4]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from eelab.physics.patterns import recognize_topology


class TestPatternRecognizer(unittest.TestCase):
    def test_rc_lowpass_canonical(self) -> None:
        netlist = """
        * RC Low-Pass Filter
        V1 in 0 AC 1
        R1 in out 10k
        C1 out 0 100n
        .ac dec 20 1 100k
        .end
        """
        pat = recognize_topology(netlist)
        self.assertIsNotNone(pat)
        assert pat is not None
        self.assertEqual(pat.name, "rc_lowpass")
        self.assertAlmostEqual(pat.analytic["tau_s"], 1e-3, places=10)
        self.assertAlmostEqual(pat.analytic["fc_hz"], 159.154943, places=2)

    def test_rc_highpass_canonical(self) -> None:
        netlist = """
        V1 in 0 AC 1
        C1 in out 100n
        R1 out 0 10k
        .end
        """
        pat = recognize_topology(netlist)
        self.assertIsNotNone(pat)
        assert pat is not None
        self.assertEqual(pat.name, "rc_highpass")
        self.assertAlmostEqual(pat.analytic["fc_hz"], 159.154943, places=2)

    def test_voltage_divider_canonical(self) -> None:
        netlist = """
        V1 in 0 DC 10
        R1 in out 10k
        R2 out 0 10k
        .op
        .end
        """
        pat = recognize_topology(netlist)
        self.assertIsNotNone(pat)
        assert pat is not None
        self.assertEqual(pat.name, "voltage_divider")
        self.assertAlmostEqual(pat.analytic["ratio"], 0.5, places=6)
        self.assertAlmostEqual(pat.analytic["vout_v"], 5.0, places=6)

    def test_opamp_inverting_canonical(self) -> None:
        netlist = """
        V1 in 0 AC 1
        Rin in inv 1k
        Rf inv out 10k
        XU1 0 inv vcc vee out LM358
        .end
        """
        pat = recognize_topology(netlist)
        self.assertIsNotNone(pat)
        assert pat is not None
        self.assertEqual(pat.name, "opamp_inverting")
        self.assertAlmostEqual(pat.analytic["gain"], -10.0, places=6)

    def test_opamp_noninverting_canonical(self) -> None:
        netlist = """
        V1 in 0 AC 1
        Rg inv 0 1k
        Rf out inv 9k
        XU1 in inv vcc vee out LM358
        .end
        """
        pat = recognize_topology(netlist)
        self.assertIsNotNone(pat)
        assert pat is not None
        self.assertEqual(pat.name, "opamp_noninverting")
        self.assertAlmostEqual(pat.analytic["gain"], 10.0, places=6)

    def test_common_emitter_canonical(self) -> None:
        netlist = """
        Vcc vcc 0 DC 12
        Rc vcc col 4.7k
        Re emit 0 470
        R1 vcc base 47k
        R2 base 0 10k
        Q1 col base emit 2N3904
        .end
        """
        pat = recognize_topology(netlist)
        self.assertIsNotNone(pat)
        assert pat is not None
        self.assertEqual(pat.name, "common_emitter")
        self.assertAlmostEqual(pat.analytic["est_gain"], -10.0, delta=0.5)

    def test_led_current_limiter_canonical(self) -> None:
        netlist = """
        V1 in 0 DC 5
        R1 in anode 330
        D1 anode 0 LED_RED
        .end
        """
        pat = recognize_topology(netlist)
        self.assertIsNotNone(pat)
        assert pat is not None
        self.assertEqual(pat.name, "led_current_limiter")
        self.assertAlmostEqual(pat.analytic["r_ohm"], 330.0, places=6)

    def test_buck_converter_canonical(self) -> None:
        netlist = """
        Vin vin 0 DC 12
        M1 vin gate sw sw NMOS
        D1 0 sw SCHOTTKY
        L1 sw out 10u
        C1 out 0 22u
        Rload out 0 5
        .end
        """
        pat = recognize_topology(netlist)
        self.assertIsNotNone(pat)
        assert pat is not None
        self.assertEqual(pat.name, "buck_converter")
        self.assertAlmostEqual(pat.analytic["l_h"], 10e-6, places=10)
        self.assertAlmostEqual(pat.analytic["c_f"], 22e-6, places=10)

    def test_rlc_series_canonical(self) -> None:
        netlist = """
        V1 in 0 AC 1
        R1 in n1 10
        L1 n1 n2 1m
        C1 n2 0 1u
        .end
        """
        pat = recognize_topology(netlist)
        self.assertIsNotNone(pat)
        assert pat is not None
        self.assertEqual(pat.name, "rlc_series")
        self.assertAlmostEqual(pat.analytic["f0_hz"], 5032.92121, places=1)

    def test_non_matching_no_false_positive(self) -> None:
        netlist = """
        * Floating meaningless components
        R1 a b 1k
        R2 c d 2k
        C1 e f 10n
        .end
        """
        self.assertIsNone(recognize_topology(netlist))

    def test_empty_netlist_returns_none(self) -> None:
        self.assertIsNone(recognize_topology("* comment only\n.end\n"))


if __name__ == "__main__":
    unittest.main()
