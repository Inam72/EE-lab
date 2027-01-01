from pathlib import Path

from eelab.adapters.github_flow import build_publish_payload, choose_github_action
from eelab.adapters.recipes import install_from_recipe, list_recipes, load_recipe
from eelab.adapters.serial_lease import SerialLeaseManager
from eelab.adapters.shell import build_shell_registry_entries


def test_recipes_load_and_install_manifest(tmp_path: Path) -> None:
    recipes_dir = Path("recipes")
    names = list_recipes(recipes_dir)
    for expected in ("ngspice", "openems", "scikit-rf", "sigrok", "ltspice", "kicad", "arduino"):
        assert expected in names

    ngspice = load_recipe(recipes_dir / "ngspice.toml")
    assert ngspice.name == "ngspice"
    assert ngspice.install_hint

    manifest = install_from_recipe(ngspice, plugins_dir=tmp_path / "plugins", confirmed=False)
    assert manifest["status"] == "needs_confirmation"

    manifest2 = install_from_recipe(ngspice, plugins_dir=tmp_path / "plugins", confirmed=True)
    assert manifest2["status"] == "installed"
    assert (tmp_path / "plugins" / "ngspice" / "manifest.json").exists()


def test_shell_integration_entries() -> None:
    entries = build_shell_registry_entries(Path("eelab.exe"))
    keys = {e["key"] for e in entries}
    assert r"HKCR\*\shell\OpenWithEELab" in keys
    assert r"HKCR\eelab" in keys


def test_github_publish_vs_push() -> None:
    assert choose_github_action(has_remote=False) == "publish"
    assert choose_github_action(has_remote=True) == "push"
    payload = build_publish_payload("my-board", private=True)
    assert payload == {"name": "my-board", "private": True}


def test_serial_lease_manager() -> None:
    mgr = SerialLeaseManager()
    assert mgr.lease("COM11", "arduino") is True
    assert mgr.lease("COM11", "python") is False
    assert mgr.release("COM11", "arduino") is True
    assert mgr.lease("COM11", "python") is True
