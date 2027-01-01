"""Offline TOML physical and engineering constants loader."""
from __future__ import annotations

import pathlib
import tomllib
from typing import Any

_CONSTANTS_DIR = pathlib.Path(__file__).resolve().parent


def load_constant_table(name: str) -> dict[str, Any]:
    """Load one constants TOML table by stem name (e.g. 'fundamental', 'awg')."""
    path = _CONSTANTS_DIR / f"{name}.toml"
    if not path.is_file():
        raise FileNotFoundError(f"Unknown constants table: {name!r}")
    with path.open("rb") as fh:
        return tomllib.load(fh)


def list_constant_tables() -> list[str]:
    """Return sorted names of available constants TOML files."""
    return sorted(p.stem for p in _CONSTANTS_DIR.glob("*.toml"))


def get_fundamental(name: str) -> float:
    """Return numeric SI value of a fundamental constant by symbol (e.g. 'k_B', 'q', 'c')."""
    data = load_constant_table("fundamental")
    constants = data["constants"]
    if name not in constants:
        raise KeyError(f"Unknown fundamental constant: {name!r}")
    return float(constants[name]["value"])


__all__ = ["get_fundamental", "list_constant_tables", "load_constant_table"]
