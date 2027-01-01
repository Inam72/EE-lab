"""TOML recipe loader and manifest installer (stdlib tomllib)."""

from __future__ import annotations

import json
import shutil
import tomllib
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ToolRecipe:
    """Parsed tool recipe definition from recipes/<tool>.toml."""

    name: str
    display_name: str
    executables: tuple[str, ...]
    extensions: tuple[str, ...]
    install_hint: str


def list_recipes(recipes_dir: Path) -> list[str]:
    if not recipes_dir.exists():
        return []
    return sorted(p.stem for p in recipes_dir.glob("*.toml"))


def load_recipe(path: Path) -> ToolRecipe:
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    return ToolRecipe(
        name=str(raw["name"]),
        display_name=str(raw.get("display_name", raw["name"])),
        executables=tuple(str(x) for x in raw.get("executables", [])),
        extensions=tuple(str(x) for x in raw.get("extensions", [])),
        install_hint=str(raw.get("install_hint", "")),
    )


def install_from_recipe(
    recipe: ToolRecipe,
    plugins_dir: Path,
    confirmed: bool = False,
) -> dict[str, object]:
    """Detect executable, require confirmation if missing, and write manifest atomically."""
    detected = next((shutil.which(e) for e in recipe.executables if shutil.which(e)), None)
    if detected is None and not confirmed:
        return {
            "tool": recipe.name,
            "status": "needs_confirmation",
            "install_hint": recipe.install_hint,
        }
    target_dir = plugins_dir / recipe.name
    target_dir.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, object] = {
        "name": recipe.name,
        "display_name": recipe.display_name,
        "executable": detected,
        "extensions": list(recipe.extensions),
        "install_hint": recipe.install_hint,
        "status": "installed",
    }
    manifest_path = target_dir / "manifest.json"
    tmp = manifest_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(manifest_path)
    return manifest
