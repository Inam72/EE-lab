#!/usr/bin/env python3
"""Enforce C5: one-way layer import direction.

shared <- physics <- adapters <- daemon <- launcher
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

ALLOWED: dict[str, frozenset[str]] = {
    "shared": frozenset(),
    "physics": frozenset({"shared"}),
    "adapters": frozenset({"shared", "physics"}),
    "daemon": frozenset({"shared", "physics", "adapters"}),
    "cli": frozenset({"shared", "daemon"}),
    "launcher": frozenset({"shared", "physics", "adapters", "daemon"}),
}


def layer_of(path: Path) -> str | None:
    parts = path.parts
    if len(parts) >= 3 and parts[0] == "src" and parts[1] == "eelab":
        candidate = parts[2]
        if candidate in ALLOWED:
            return candidate
    return None


def main() -> int:
    errors: list[str] = []
    for path in sorted(Path("src/eelab").rglob("*.py")):
        src_layer = layer_of(path)
        if src_layer is None:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            target: str | None = None
            if (
                isinstance(node, ast.ImportFrom)
                and node.module
                and node.module.startswith("eelab.")
            ):
                parts = node.module.split(".")
                if len(parts) >= 2:
                    target = parts[1]
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("eelab."):
                        parts = alias.name.split(".")
                        if len(parts) >= 2:
                            target = parts[1]
            if target is not None and target != src_layer and target not in ALLOWED[src_layer]:
                errors.append(
                    f"{path}:{getattr(node, 'lineno', 0)}: "
                    f"layer '{src_layer}' must not import '{target}'"
                )
    if errors:
        for err in errors:
            sys.stderr.write(err + "\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
