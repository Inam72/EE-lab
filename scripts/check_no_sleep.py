#!/usr/bin/env python3
"""Enforce C2: no time.sleep() calls inside src/."""

from __future__ import annotations

import ast
import sys
from pathlib import Path


def check_file(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    errors: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if (
                isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "time"
                and node.func.attr == "sleep"
            ):
                errors.append(f"{path}:{node.lineno}: time.sleep() forbidden in src/")
            elif isinstance(node.func, ast.Name) and node.func.id == "sleep":
                errors.append(f"{path}:{node.lineno}: sleep() forbidden in src/")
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
