#!/usr/bin/env python3
"""Enforce C1: no print() calls inside src/."""

from __future__ import annotations

import ast
import sys
from pathlib import Path


def check_file(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    errors: list[str] = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "print"
        ):
            errors.append(f"{path}:{node.lineno}: print() forbidden in src/ (use logging)")
    return errors


def main() -> int:
    root = Path("src")
    errors: list[str] = []
    for path in sorted(root.rglob("*.py")):
        errors.extend(check_file(path))
    if errors:
        for err in errors:
            sys.stderr.write(err + "\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
