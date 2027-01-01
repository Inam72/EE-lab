"""Unit tests for reverse synthesis procedures (filter, divider, LED, amp, bias, power, noise)."""
from __future__ import annotations

import math
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[4]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from eelab.physics.synth import synthesize


class TestSynthesizer(unittest.TestCase):
    def test_synth_rc_lowpass(self) -> None:
        prop = synthesize({"kind": "rc_lowpass", "fc_hz": 1000.0, "c_f": 100e-9, "series": "E24"})
        self.assertEqual(prop.kind, "rc_lowpass")
        r = prop.components["R"]
        c = prop.components["C"]
        fc_got = 1.0 / (2.0 * math.pi * r * c)
        self.assertLessEqual(abs(fc_got - 1000.0) / 1000.0, 0.05)

    def test_synth_voltage_divider(self) -> None:
        prop = synthesize({"kind": "voltage_divider", "vin": 12.0, "vout": 3.3, "r2_ohm": 10_000.0})
        r1 = prop.components["R1"]
        r2 = prop.components["R2"]
        vout_got = 12.0 * r2 / (r1 + r2)
        self.assertLessEqual(abs(vout_got - 3.3) / 3.3, 0.05)

    def test_synth_led_limiter(self) -> None:
        prop = synthesize({"kind": "led", "v_supply": 5.0, "v_f": 2.0, "i_led_a": 0.010})
        r = prop.components["R"]
        self.assertAlmostEqual(r, 300.0, delta=30.0)
        self.assertIn("power_w", prop.achieved)

    def test_synth_opamp_inverting(self) -> None:
        prop = synthesize({"kind": "opamp_inverting", "gain": -10.0, "rin_ohm": 1_000.0})
        self.assertAlmostEqual(prop.components["Rf"] / prop.components["Rin"], 10.0, delta=0.5)

    def test_synth_common_emitter_bias(self) -> None:
        prop = synthesize({"kind": "common_emitter_bias", "vcc": 12.0, "ic_a": 0.002, "gain": 10.0})
        self.assertGreater(prop.components["Rc"], 0.0)
        self.assertGreater(prop.components["Re"], 0.0)
        self.assertAlmostEqual(prop.achieved["est_gain"], 10.0, delta=1.5)

    def test_synth_buck_stage(self) -> None:
        prop = synthesize({
            "kind": "buck",
            "vin": 12.0,
            "vout": 5.0,
            "iout": 2.0,
            "fsw_hz": 500_000.0,
            "ripple_frac": 0.3,
            "v_ripple": 0.05,
        })
        self.assertAlmostEqual(prop.achieved["duty"], 5.0 / 12.0, places=4)
        self.assertGreater(prop.components["L"], 1e-6)
        self.assertGreater(prop.components["Cout"], 1e-6)

    def test_synth_noise_max_resistance(self) -> None:
        prop = synthesize({"kind": "noise", "vn_max_rms": 1.3e-6, "bw_hz": 10_000.0, "temp_k": 300.0})
        self.assertGreater(prop.components["R_max"], 9_000.0)
        self.assertLess(prop.components["R_max"], 11_000.0)

    def test_unknown_kind_raises(self) -> None:
        with self.assertRaises(ValueError):
            synthesize({"kind": "flux_capacitor"})


if __name__ == "__main__":
    unittest.main()
