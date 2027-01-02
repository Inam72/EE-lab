"""Edge-case coverage for the safe engineering expression evaluator."""
from __future__ import annotations

import math
import unittest

from eelab.physics.evaluator import DomainError, coerce_value, evaluate, evaluate_rc
from eelab.physics.units import DIM_DIMENSIONLESS, DIM_VOLTAGE, DimensionError, Value


class TestEvaluatorFunctions(unittest.TestCase):
    def test_math_functions_and_complex_values(self) -> None:
        self.assertAlmostEqual(evaluate("sqrt(9)").nominal, 3.0)
        self.assertAlmostEqual(evaluate("log(e)").nominal, 1.0)
        self.assertAlmostEqual(evaluate("log10(100)").nominal, 2.0)
        self.assertAlmostEqual(evaluate("exp(1)").nominal, math.e)
        self.assertAlmostEqual(evaluate("sin(pi / 2)").nominal, 1.0)
        self.assertAlmostEqual(evaluate("cos(0)").nominal, 1.0)
        self.assertAlmostEqual(evaluate("atan2(3, 4)").nominal, math.atan2(3, 4))
        self.assertAlmostEqual(evaluate("sinh(1)").nominal, math.sinh(1))
        self.assertAlmostEqual(evaluate("cosh(1)").nominal, math.cosh(1))
        self.assertAlmostEqual(evaluate("tanh(1)").nominal, math.tanh(1))

        self.assertAlmostEqual(evaluate("sqrt(-1j)").magnitude, 1.0)
        self.assertAlmostEqual(complex(evaluate("log(-1j)").value).imag, -math.pi / 2)
        self.assertAlmostEqual(
            complex(evaluate("log10(-1j)").value).imag,
            -math.pi / (2 * math.log(10)),
        )
        self.assertAlmostEqual(evaluate("phase(1j)").nominal, 90.0)
        self.assertAlmostEqual(evaluate("phase_rad(1j)").nominal, math.pi / 2)
        self.assertEqual(evaluate("real(1 + 2j)").nominal, 1.0)
        self.assertEqual(evaluate("imag(1 + 2j)").nominal, 2.0)
        self.assertEqual(evaluate("imag(4)").nominal, 0.0)

    def test_domain_and_dimension_guards_for_functions(self) -> None:
        for expression in ("sqrt(-1)", "log(0)", "log10(-1)", "exp(710)", "db(0)", "db_pow(0)"):
            with self.subTest(expression=expression), self.assertRaises(DomainError):
                evaluate(expression)
        for expression in ("asin(2)", "acos(-2)"):
            with self.subTest(expression=expression), self.assertRaises(DomainError):
                evaluate(expression)
        for expression in ("log(2V)", "log10(3V)", "sin(1V)", "sqrt(4V)"):
            with self.subTest(expression=expression), self.assertRaises(DimensionError):
                evaluate(expression)

        with self.assertRaises(DimensionError):
            evaluate("atan2(5V, 3A)")
        with self.assertRaises(DimensionError):
            evaluate("2 ** 3V")

    def test_parallel_min_max_and_decibel_functions(self) -> None:
        self.assertAlmostEqual(evaluate("par(10ohm, 10ohm)").nominal, 5.0)
        self.assertEqual(evaluate("min(4, 2, 8)").nominal, 2.0)
        self.assertEqual(evaluate("max(4V, 2V, 8V)").nominal, 8.0)
        self.assertAlmostEqual(evaluate("db(10)").nominal, 20.0)
        self.assertAlmostEqual(evaluate("db_pow(10)").nominal, 10.0)

        for expression in ("par(1)", "min()", "max()"):
            with self.subTest(expression=expression), self.assertRaises(ValueError):
                evaluate(expression)
        for expression in ("par(1, 0)", "0 ** -1"):
            with self.subTest(expression=expression), self.assertRaises(DomainError):
                evaluate(expression)
        for expression in ("par(1V, 1A)", "min(1V, 1A)", "max(1V, 1A)"):
            with self.subTest(expression=expression), self.assertRaises(DimensionError):
                evaluate(expression)

    def test_ast_rejects_unknown_or_unsupported_constructs(self) -> None:
        expressions = ("", "1 +", "unknown", "True", "1 // 2", "~1", "(1, 2)", "1 if 2 else 3")
        for expression in expressions:
            with self.subTest(expression=expression), self.assertRaises(ValueError):
                evaluate(expression)
        with self.assertRaises(ValueError):
            evaluate("__import__('os')")
        with self.assertRaises(ValueError):
            evaluate("sqrt(value=4)")
        with self.assertRaises(ValueError):
            evaluate("10xyz")
        with self.assertRaises(ValueError):
            evaluate(3)  # type: ignore[arg-type]  # exercise runtime guard for non-string caller input

    def test_coercion_variables_and_rc_dimensions(self) -> None:
        existing = Value(4.0, DIM_VOLTAGE)
        self.assertIs(coerce_value(existing), existing)
        self.assertEqual(coerce_value("5V").dim, DIM_VOLTAGE)
        self.assertEqual(coerce_value(5).dim, DIM_DIMENSIONLESS)
        self.assertEqual(coerce_value(5, "V").dim, DIM_VOLTAGE)
        with self.assertRaises(TypeError):
            coerce_value(True)
        with self.assertRaises(TypeError):
            coerce_value([])

        tau = evaluate("r * c", {"r": "10kΩ", "c": "100nF"})
        self.assertAlmostEqual(tau.nominal, 1e-3)
        self.assertAlmostEqual(evaluate_rc("10kΩ", "100nF")["tau_s"], 1e-3)
        with self.assertRaises(DimensionError):
            evaluate_rc("5V", "100nF")


if __name__ == "__main__":
    unittest.main()
