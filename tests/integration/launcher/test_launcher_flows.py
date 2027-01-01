"""Integration tests for Bit 2 launcher click paths, badges, and dead-daemon independence."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from eelab.launcher.contracts import BadgeUpdate, LaunchMode
from eelab.launcher.db.repository import LauncherRepository
from eelab.launcher.launch import ToolLauncher
from eelab.launcher.ui.main_window import LauncherMainWindow


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def test_click_tile_launches_with_daemon_dead(qapp: QApplication, tmp_path: Path) -> None:
    spawned: list[list[str]] = []

    def fake_spawn(argv: list[str], *, shell: bool) -> int:
        assert shell is False
        spawned.append(argv)
        return 1001

    repo = LauncherRepository(tmp_path / "launcher.db")
    try:
        repo.upsert_tool("kicad", "KiCad", "/usr/bin/kicad", is_pipeline_tool=True, installed=True)
        repo.record_recent("kicad", "/tmp/psu.kicad_pro", "PSU Rev B")
        launcher = ToolLauncher(spawn_fn=fake_spawn)
        window = LauncherMainWindow(repository=repo, tool_launcher=launcher, daemon_online=False)
        window._on_tile_launched("kicad", "/tmp/psu.kicad_pro")
        assert spawned == [["/usr/bin/kicad", "/tmp/psu.kicad_pro"]]
        window.close()
    finally:
        repo.close()


def test_project_card_badge_opens_inline_panel_and_updates(qapp: QApplication, tmp_path: Path) -> None:
    repo = LauncherRepository(tmp_path / "launcher.db")
    try:
        window = LauncherMainWindow(repository=repo, daemon_online=True)
        card = window.set_project_stages(
            "proj-amp",
            "Class-AB Amp",
            {"erc": ("stale", "input modified"), "drc": ("failed", "1 clearance")},
        )
        assert card.inline_panel.isHidden() is True
        card.stage_buttons["erc"].click()
        assert card.inline_panel.isHidden() is False
        assert "stale" in card.panel_label.text()

        window.apply_badge_update(
            BadgeUpdate(project_id="proj-amp", stage_name="erc", state="fresh", detail="all clean")
        )
        assert "fresh" in card.panel_label.text()
        window.close()
    finally:
        repo.close()


def test_inline_confirm_bar_executes_without_modal(qapp: QApplication, tmp_path: Path) -> None:
    repo = LauncherRepository(tmp_path / "launcher.db")
    try:
        repo.upsert_tool("kicad", "KiCad", "/usr/bin/kicad")
        repo.record_recent("kicad", "/tmp/old.kicad_pro", "Old Board")
        window = LauncherMainWindow(repository=repo, daemon_online=False)
        window._on_tile_menu_action("kicad", "/tmp/old.kicad_pro", "Remove")
        assert window.confirm_bar.isHidden() is False
        window.confirm_bar.confirm_button.click()
        assert window.confirm_bar.isHidden() is True
        assert repo.list_recents() == []
        window.close()
    finally:
        repo.close()


def test_theme_toggle_persists_in_launcher_db(qapp: QApplication, tmp_path: Path) -> None:
    repo = LauncherRepository(tmp_path / "launcher.db")
    try:
        window = LauncherMainWindow(repository=repo, daemon_online=False)
        window.settings_panel.theme_combo.setCurrentText("light")
        assert repo.get_pref("theme") == "light"
        window.close()
    finally:
        repo.close()
