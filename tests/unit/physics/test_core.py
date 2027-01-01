"""Unit tests for physics core: units, tolerance, evaluator, and static guards."""
from __future__ import annotations

import ast
import math
import pathlib
import re
import sys
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[3]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from eelab.physics.evaluator import DomainError, evaluate, evaluate_rc
from eelab.physics.tolerance import (
    ToleranceRange,
    parse_tolerance,
    propagate_interval,
    propagate_rss,
    snap_e_series,
)
from eelab.physics.units import (
    DIM_CURRENT,
    DIM_DIMENSIONLESS,
    DIM_FREQUENCY,
    DIM_RESISTANCE,
    DIM_TIME,
    DIM_VOLTAGE,
    DimensionError,
    Value,
    format_engineering,
    parse_quantity,
)


class TestUnits(unittest.TestCase):
    def test_parse_engineering_prefixes(self) -> None:
        r = parse_quantity("10kΩ")
        self.assertAlmostEqual(r.nominal, 10_000.0)
        self.assertEqual(r.dim, DIM_RESISTANCE)

        c = parse_quantity("100nF")
        self.assertAlmostEqual(c.nominal, 100e-9)

        tau = r * c
        self.assertEqual(tau.dim, DIM_TIME)
        self.assertAlmostEqual(tau.nominal, 1e-3, places=12)

    def test_dimensional_mismatch_rejected(self) -> None:
        v = parse_quantity("5V")
        i = parse_quantity("10mA")
        with self.assertRaises(DimensionError):
            _ = v + i
        with self.assertRaises(DimensionError):
            _ = v - i

    def test_ohms_law_dimensions(self) -> None:
        v = parse_quantity("12V")
        r = parse_quantity("1kohm")
        i = v / r
        self.assertEqual(i.dim, DIM_CURRENT)
        self.assertAlmostEqual(i.nominal, 0.012, places=9)
        self.assertEqual((v / i).dim, DIM_RESISTANCE)
        self.assertEqual((i * r).dim, DIM_VOLTAGE)

    def test_complex_impedance(self) -> None:
        r = Value(10_000.0, DIM_RESISTANCE)
        xc = Value(complex(0.0, -10_000.0), DIM_RESISTANCE)
        z = r + xc
        self.assertAlmostEqual(abs(z.value), math.sqrt(2.0) * 10_000.0, places=6)
        self.assertAlmostEqual(z.phase_deg(), -45.0, places=6)

    def test_format_engineering(self) -> None:
        self.assertEqual(format_engineering(1e-3, "s"), "1.00 ms")
        self.assertEqual(format_engineering(159.1549, "Hz", sig_figs=3), "159 Hz")
        self.assertEqual(format_engineering(10_000.0, "Ω", sig_figs=3), "10.0 kΩ")
        self.assertEqual(format_engineering(100e-9, "F", sig_figs=3), "100 nF")
        self.assertEqual(format_engineering(0.0, "V"), "0 V")

    def test_dimensionless_power_and_freq(self) -> None:
        f = Value(1.0, DIM_DIMENSIONLESS) / Value(1e-3, DIM_TIME)
        self.assertEqual(f.dim, DIM_FREQUENCY)
        self.assertAlmostEqual(f.nominal, 1000.0)


class TestTolerance(unittest.TestCase):
    def test_parse_tolerance_variants(self) -> None:
        t1 = parse_tolerance("10k±1%")
        self.assertAlmostEqual(t1.nominal, 10_000.0)
        self.assertAlmostEqual(t1.min_val, 9_900.0)
        self.assertAlmostEqual(t1.max_val, 10_100.0)
        self.assertAlmostEqual(t1.rel_tol, 0.01)

        t2 = parse_tolerance("100n ±10%")
        self.assertAlmostEqual(t2.nominal, 100e-9, places=15)
        self.assertAlmostEqual(t2.min_val, 90e-9, places=15)
        self.assertAlmostEqual(t2.max_val, 110e-9, places=15)

        t3 = parse_tolerance("5V +/-0.5%")
        self.assertAlmostEqual(t3.nominal, 5.0)
        self.assertAlmostEqual(t3.min_val, 4.975)
        self.assertAlmostEqual(t3.max_val, 5.025)

    def test_interval_and_rss_propagation(self) -> None:
        r = parse_tolerance("10k±1%")
        c = parse_tolerance("100n±10%")
        interval = propagate_interval(lambda a, b: 1.0 / (2.0 * math.pi * a * b), [r, c])
        expected_nom = 1.0 / (2.0 * math.pi * 10_000.0 * 100e-9)
        expected_min = 1.0 / (2.0 * math.pi * 10_100.0 * 110e-9)
        expected_max = 1.0 / (2.0 * math.pi * 9_900.0 * 90e-9)
        self.assertAlmostEqual(interval.nominal, expected_nom, places=6)
        self.assertAlmostEqual(interval.min_val, expected_min, places=6)
        self.assertAlmostEqual(interval.max_val, expected_max, places=6)

        rss = propagate_rss(lambda a, b: 1.0 / (2.0 * math.pi * a * b), [r, c])
        self.assertLess(rss.rel_tol, interval.rel_tol)
        self.assertAlmostEqual(rss.rel_tol, math.sqrt(0.01**2 + 0.10**2), delta=0.005)

    def test_snap_e_series(self) -> None:
        self.assertAlmostEqual(snap_e_series(10_200.0, "E12"), 10_000.0)
        self.assertAlmostEqual(snap_e_series(4_750.0, "E24"), 4_700.0)
        self.assertAlmostEqual(snap_e_series(1_591.5, "E96"), 1_580.0, delta=20.0)
        with self.assertRaises(ValueError):
            snap_e_series(1_000.0, "E48")


class TestEvaluator(unittest.TestCase):
    def test_evaluate_scalar_and_units(self) -> None:
        val = evaluate("10kohm * 100nF")
        self.assertEqual(val.dim, DIM_TIME)
        self.assertAlmostEqual(val.nominal, 1e-3, places=12)

        fc = evaluate("1 / (2 * pi * 10kohm * 100nF)")
        self.assertEqual(fc.dim, DIM_FREQUENCY)
        self.assertAlmostEqual(fc.nominal, 159.154943, places=3)

    def test_evaluate_tolerance_propagation(self) -> None:
        val = evaluate("10k±1%")
        self.assertIsInstance(val.tolerance, ToleranceRange)
        assert val.tolerance is not None
        self.assertAlmostEqual(val.tolerance.min_val, 9_900.0)
        self.assertAlmostEqual(val.tolerance.max_val, 10_100.0)

        tau = evaluate("(10kohm±1%) * (100nF±10%)")
        assert tau.tolerance is not None
        self.assertAlmostEqual(tau.tolerance.min_val, 9_900.0 * 90e-9, places=12)
        self.assertAlmostEqual(tau.tolerance.max_val, 10_100.0 * 110e-9, places=12)

    def test_evaluate_parallel_and_complex(self) -> None:
        rp = evaluate("par(10kohm, 10kohm)")
        self.assertEqual(rp.dim, DIM_RESISTANCE)
        self.assertAlmostEqual(rp.nominal, 5_000.0, places=6)

        h = evaluate("1 / (1 + j * 2 * pi * 159.154943Hz * 10kohm * 100nF)")
        self.assertAlmostEqual(abs(h.value), 1.0 / math.sqrt(2.0), places=4)
        self.assertAlmostEqual(h.phase_deg(), -45.0, places=2)

    def test_evaluate_rejects_bad_dimension_and_domain(self) -> None:
        with self.assertRaises(DimensionError):
            evaluate("5V + 2A")
        with self.assertRaises(DomainError):
            evaluate("sqrt(-1)")
        with self.assertRaises(DomainError):
            evaluate("10 / 0")
        with self.assertRaises(ValueError):
            evaluate("__import__('os').system('echo bad')")

    def test_palette_rc_latency_budget(self) -> None:
        # Palette requirement: RC 10k 100n -> tau=1ms, fc=159Hz. p50 <= 5ms, p99 <= 50ms.
        res = evaluate_rc("10k", "100n")
        self.assertEqual(res["tau_formatted"], "1.00 ms")
        self.assertEqual(res["fc_formatted"], "159 Hz")
        self.assertAlmostEqual(res["tau_s"], 1e-3, places=12)
        self.assertAlmostEqual(res["fc_hz"], 159.154943, places=3)

        timings_ms: list[float] = []
        for _ in range(100):
            t0 = time.perf_counter()
            evaluate_rc("10k", "100n")
            timings_ms.append((time.perf_counter() - t0) * 1000.0)
        timings_ms.sort()
        p50 = timings_ms[49]
        p99 = timings_ms[98]
        self.assertLessEqual(p50, 5.0, f"p50={p50:.3f}ms exceeded 5ms")
        self.assertLessEqual(p99, 50.0, f"p99={p99:.3f}ms exceeded 50ms")


class TestPhysicsStaticGuards(unittest.TestCase):
    def test_no_forbidden_patterns_in_physics_src(self) -> None:
        physics_dir = SRC / "eelab" / "physics"
        forbidden_imports = {"requests", "urllib", "socket", "http", "aiohttp", "httpx"}
        hardcoded_path_re = re.compile(r"[A-Za-z]:\\(Users|Program Files)")
        py_files = sorted(physics_dir.rglob("*.py"))
        self.assertGreater(len(py_files), 0)

        for path in py_files:
            text = path.read_text(encoding="utf-8")
            tree = ast.parse(text, filename=str(path))
            self.assertIsNone(hardcoded_path_re.search(text), f"hardcoded path in {path}")
            self.assertNotIn("continue below", text.lower(), f"orphan marker in {path}")
            self.assertNotIn("resume from here", text.lower(), f"orphan marker in {path}")

            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertNotIn(top, forbidden_imports, f"network import {top} in {path}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".")[0]
                    self.assertNotIn(top, forbidden_imports, f"network import {top} in {path}")
                elif isinstance(node, ast.Call):
                    if isinstance(node.func, ast.Name) and node.func.id == "print":
                        self.fail(f"print() forbidden in {path}:{node.lineno}")
                    if isinstance(node.func, ast.Attribute) and node.func.attr == "sleep":
                        if isinstance(node.func.value, ast.Name) and node.func.value.id == "time":
                            self.fail(f"time.sleep() forbidden in {path}:{node.lineno}")
                elif isinstance(node, ast.ExceptHandler):
                    if len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
                        self.fail(f"except: pass forbidden in {path}:{node.lineno}")


if __name__ == "__main__":
    unittest.main()
