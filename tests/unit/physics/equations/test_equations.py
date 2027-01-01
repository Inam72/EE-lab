"""Per-equation verification tests across all 14 physics domains.

Checks for every single equation:
  - >= 100 equations total across all 14 required domains
  - Non-empty citation (source)
  - Forward test (known inputs -> expected output)
  - Backward test (solve for one input)
  - Domain test (out-of-domain input rejected with DomainError)
  - Unit test (dimensional mismatch rejected with DimensionError)
  - verified == True and non-empty verified_at_commit (set by verify runner)
"""
from __future__ import annotations

import math
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[4]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from eelab.physics.equations import (
    EXPECTED_DOMAINS,
    Equation,
    check_equation_backward,
    check_equation_domain,
    check_equation_forward,
    check_equation_unit,
    list_domains,
    load_all_equations,
)


class TestEquationsLibrary(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.equations: list[Equation] = load_all_equations()

    def test_all_domains_present_and_over_100_equations(self) -> None:
        present = set(list_domains())
        self.assertEqual(present, set(EXPECTED_DOMAINS))
        self.assertGreaterEqual(len(self.equations), 100)

    def test_unique_ids_and_citations(self) -> None:
        seen: set[str] = set()
        for eq in self.equations:
            self.assertNotIn(eq.id, seen, f"Duplicate equation id: {eq.id}")
            seen.add(eq.id)
            self.assertTrue(eq.source.strip(), f"Missing citation for {eq.id}")
            self.assertTrue(eq.formula.strip(), f"Missing formula for {eq.id}")
            self.assertTrue(eq.verified, f"Equation {eq.id} is not verified")
            self.assertTrue(eq.verified_at_commit.strip(), f"Equation {eq.id} missing verified_at_commit")

    def test_every_equation_forward_backward_domain_unit(self) -> None:
        for eq in self.equations:
            with self.subTest(eq=eq.id, check="forward"):
                got, expected, rel_tol = check_equation_forward(eq)
                if expected == 0.0:
                    self.assertAlmostEqual(got, expected, delta=max(1e-9, rel_tol))
                else:
                    self.assertLessEqual(
                        abs(got - expected) / abs(expected),
                        rel_tol,
                        f"{eq.id} forward mismatch: got={got}, expected={expected}, rel_tol={rel_tol}",
                    )
                self.assertTrue(math.isfinite(got))

            with self.subTest(eq=eq.id, check="backward"):
                got_b, exp_b, tol_b = check_equation_backward(eq)
                if exp_b == 0.0:
                    self.assertAlmostEqual(got_b, exp_b, delta=max(1e-9, tol_b))
                else:
                    self.assertLessEqual(
                        abs(got_b - exp_b) / abs(exp_b),
                        tol_b,
                        f"{eq.id} backward mismatch: got={got_b}, expected={exp_b}, rel_tol={tol_b}",
                    )
                self.assertTrue(math.isfinite(got_b))

            with self.subTest(eq=eq.id, check="domain"):
                self.assertTrue(check_equation_domain(eq), f"{eq.id} did not reject out-of-domain input")

            with self.subTest(eq=eq.id, check="unit"):
                self.assertTrue(check_equation_unit(eq), f"{eq.id} did not reject unit mismatch")


if __name__ == "__main__":
    unittest.main()
