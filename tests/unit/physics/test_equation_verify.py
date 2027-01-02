"""Tests for the equation verification runner and its atomic TOML updates."""
from __future__ import annotations

import hashlib
import pathlib
import shutil
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import eelab.physics.equations.verify as verify_runner


class TestEquationVerificationRunner(unittest.TestCase):
    def _copy_domain_files(self, target: pathlib.Path, domains: list[str]) -> None:
        source = pathlib.Path(verify_runner.__file__).parent
        for domain in domains:
            shutil.copyfile(source / f"{domain}.toml", target / f"{domain}.toml")

    def test_verify_all_passes_and_writes_flags_only_in_target_directory(self) -> None:
        domains = verify_runner.list_domains()
        with tempfile.TemporaryDirectory() as tmp:
            target = pathlib.Path(tmp)
            self._copy_domain_files(target, domains)
            with (
                patch.object(verify_runner, "_EQUATIONS_DIR", target),
                patch.object(verify_runner, "_resolve_commit_ref", return_value="test-ref"),
            ):
                passed, total, failures = verify_runner.verify_all_equations(write_flags=True)

            self.assertEqual(passed, total)
            self.assertGreater(total, 100)
            self.assertEqual(failures, [])
            for domain in domains:
                self.assertIn('verified = true', (target / f"{domain}.toml").read_text(encoding="utf-8"))
                self.assertIn('verified_at_commit = "test-ref"', (target / f"{domain}.toml").read_text(encoding="utf-8"))

    def test_failed_equations_are_reported_and_marked_unverified(self) -> None:
        domain = verify_runner.list_domains()[0]
        equations = verify_runner.load_domain(domain)
        with tempfile.TemporaryDirectory() as tmp:
            target = pathlib.Path(tmp)
            self._copy_domain_files(target, [domain])
            with (
                patch.object(verify_runner, "_EQUATIONS_DIR", target),
                patch.object(verify_runner, "list_domains", return_value=[domain]),
                patch.object(verify_runner, "load_domain", return_value=equations[:1]),
                patch.object(verify_runner, "_resolve_commit_ref", return_value="test-ref"),
                patch.object(
                    verify_runner,
                    "check_equation_forward",
                    side_effect=ValueError("invalid forward sample"),
                ),
                patch.object(
                    verify_runner,
                    "check_equation_backward",
                    side_effect=ValueError("invalid backward sample"),
                ),
                patch.object(verify_runner, "check_equation_domain", return_value=False),
                patch.object(verify_runner, "check_equation_unit", return_value=False),
            ):
                passed, total, failures = verify_runner.verify_all_equations(write_flags=True)

            self.assertEqual((passed, total), (0, 1))
            self.assertEqual(len(failures), 1)
            self.assertIn("forward error", failures[0])
            self.assertIn("backward error", failures[0])
            self.assertIn("domain check", failures[0])
            self.assertIn("unit check", failures[0])
            content = (target / f"{domain}.toml").read_text(encoding="utf-8")
            self.assertIn("verified = false", content)
            self.assertIn('verified_at_commit = ""', content)

    def test_flag_writer_handles_missing_fields_and_malformed_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "domain.toml"
            path.write_text(
                '# header\n[[equations]]\nid = "valid"\n\n[[equations]]\nname = "missing id"\n',
                encoding="utf-8",
            )
            verify_runner._update_toml_verification_flags(path, {"valid": (True, "abc123")})

            content = path.read_text(encoding="utf-8")
            self.assertIn('verified = true\nverified_at_commit = "abc123"', content)
            self.assertIn('name = "missing id"', content)
            self.assertNotIn('verified_at_commit = ""', content)
            self.assertFalse(path.with_suffix(".toml.tmp").exists())

    def test_commit_reference_uses_git_or_content_hash_fallback(self) -> None:
        with patch.object(
            verify_runner.subprocess,
            "run",
            return_value=SimpleNamespace(returncode=0, stdout="a1b2c3d4\n"),
        ):
            self.assertEqual(verify_runner._resolve_commit_ref(b"equation"), "a1b2c3d4")

        with patch.object(
            verify_runner.subprocess,
            "run",
            side_effect=OSError("git unavailable"),
        ):
            digest = hashlib.sha256(b"equation").hexdigest()[:12]
            self.assertEqual(
                verify_runner._resolve_commit_ref(b"equation"),
                f"sha256:{digest}",
            )

    def test_main_propagates_verification_success_and_failure(self) -> None:
        with patch.object(verify_runner, "verify_all_equations", return_value=(1, 1, [])):
            self.assertEqual(verify_runner.main(), 0)
        with patch.object(
            verify_runner,
            "verify_all_equations",
            return_value=(0, 1, ["equation failed"]),
        ):
            self.assertEqual(verify_runner.main(), 1)


if __name__ == "__main__":
    unittest.main()
