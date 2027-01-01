"""Deterministic equation verification runner.

Runs forward, backward, domain, unit, and citation checks for every equation in
src/eelab/physics/equations/*.toml. Only when an equation passes ALL checks does
this runner atomically rewrite `verified = true` and `verified_at_commit = <ref>`.
"""
from __future__ import annotations

import hashlib
import logging
import math
import pathlib
import re
import subprocess
import sys
from typing import Final

from . import (
    check_equation_backward,
    check_equation_domain,
    check_equation_forward,
    check_equation_unit,
    list_domains,
    load_domain,
)

LOGGER = logging.getLogger(__name__)
_EQUATIONS_DIR: Final[pathlib.Path] = pathlib.Path(__file__).resolve().parent


def _resolve_commit_ref(toml_bytes: bytes) -> str:
    """Return short git HEAD sha if inside a git repo, else content-addressed sha256 prefix."""
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--short=12", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        LOGGER.warning("git rev-parse unavailable, falling back to content hash: %s", exc)
    return "sha256:" + hashlib.sha256(toml_bytes).hexdigest()[:12]


def _update_toml_verification_flags(path: pathlib.Path, status_by_id: dict[str, tuple[bool, str]]) -> None:
    """Atomically rewrite verified and verified_at_commit lines for each [[equations]] block."""
    raw = path.read_text(encoding="utf-8")
    blocks = re.split(r"(?m)(?=^\[\[equations\]\]\s*$)", raw)
    out_blocks: list[str] = []
    for block in blocks:
        if not block.startswith("[[equations]]"):
            out_blocks.append(block)
            continue
        id_match = re.search(r'(?m)^id\s*=\s*"([^"]+)"\s*$', block)
        if id_match is None:
            out_blocks.append(block)
            continue
        eq_id = id_match.group(1)
        passed, commit_ref = status_by_id.get(eq_id, (False, ""))
        verified_line = f'verified = {"true" if passed else "false"}'
        commit_line = f'verified_at_commit = "{commit_ref if passed else ""}"'

        if re.search(r"(?m)^verified\s*=", block):
            block = re.sub(r"(?m)^verified\s*=.*$", verified_line, block)
        else:
            block = block.rstrip() + "\n" + verified_line + "\n"

        if re.search(r"(?m)^verified_at_commit\s*=", block):
            block = re.sub(r"(?m)^verified_at_commit\s*=.*$", commit_line, block)
        else:
            block = block.rstrip() + "\n" + commit_line + "\n"
        out_blocks.append(block)

    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text("".join(out_blocks), encoding="utf-8")
    tmp_path.replace(path)


def verify_all_equations(write_flags: bool = True) -> tuple[int, int, list[str]]:
    """Verify every equation across all domains. Returns (passed, total, failures)."""
    passed_count = 0
    total_count = 0
    failures: list[str] = []

    for domain in list_domains():
        path = _EQUATIONS_DIR / f"{domain}.toml"
        original_bytes = path.read_bytes()
        normalized_for_hash = re.sub(
            rb'(?m)^(verified|verified_at_commit)\s*=.*$',
            b"",
            original_bytes,
        )
        commit_ref = _resolve_commit_ref(normalized_for_hash)
        equations = load_domain(domain)
        status_by_id: dict[str, tuple[bool, str]] = {}

        for eq in equations:
            total_count += 1
            eq_errors: list[str] = []

            if not eq.source.strip():
                eq_errors.append("missing source citation")

            try:
                got_f, exp_f, tol_f = check_equation_forward(eq)
                if not math.isfinite(got_f):
                    eq_errors.append(f"forward non-finite: {got_f}")
                elif exp_f == 0.0:
                    if abs(got_f) > max(1e-9, tol_f):
                        eq_errors.append(f"forward {got_f} != {exp_f}")
                elif abs(got_f - exp_f) / abs(exp_f) > tol_f:
                    eq_errors.append(f"forward {got_f} vs {exp_f} (> {tol_f})")
            except Exception as exc:
                eq_errors.append(f"forward error: {exc}")

            try:
                got_b, exp_b, tol_b = check_equation_backward(eq)
                if not math.isfinite(got_b):
                    eq_errors.append(f"backward non-finite: {got_b}")
                elif exp_b == 0.0:
                    if abs(got_b) > max(1e-9, tol_b):
                        eq_errors.append(f"backward {got_b} != {exp_b}")
                elif abs(got_b - exp_b) / abs(exp_b) > tol_b:
                    eq_errors.append(f"backward {got_b} vs {exp_b} (> {tol_b})")
            except Exception as exc:
                eq_errors.append(f"backward error: {exc}")

            if not check_equation_domain(eq):
                eq_errors.append("domain check did not raise DomainError")

            if not check_equation_unit(eq):
                eq_errors.append("unit check did not raise DimensionError")

            if eq_errors:
                failures.append(f"{eq.id}: {'; '.join(eq_errors)}")
                status_by_id[eq.id] = (False, "")
            else:
                passed_count += 1
                status_by_id[eq.id] = (True, commit_ref)

        if write_flags:
            _update_toml_verification_flags(path, status_by_id)

    return passed_count, total_count, failures


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    passed, total, failures = verify_all_equations(write_flags=True)
    LOGGER.info("Equation verification complete: %d/%d passed", passed, total)
    for err in failures:
        LOGGER.error("FAIL %s", err)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
