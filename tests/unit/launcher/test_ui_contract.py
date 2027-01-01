"""Headless PySide6 unit tests enforcing the Bit 2 UI contract."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from eelab.launcher.db.repository import LauncherRepository
from eelab.launcher.ui.main_window import LauncherMainWindow
from eelab.launcher.ui.settings_panel import SETTINGS_TABS
from eelab.launcher.ui.theme import HOVER_FADE_MS, TOAST_SLIDE_MS, build_palette_stylesheet
from eelab.launcher.ui.widgets import BadgeDot


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def test_theme_and_animation_constants() -> None:
    assert HOVER_FADE_MS == 150
    assert TOAST_SLIDE_MS == 200
    dark_qss = build_palette_stylesheet("dark", high_contrast=False)
    light_qss = build_palette_stylesheet("light", high_contrast=False)
    assert dark_qss != light_qss


def test_settings_has_exact_four_tabs() -> None:
    assert list(SETTINGS_TABS) == ["General", "Tools", "Projects", "About"]


def test_badge_dot_colors_and_non_pipeline_hidden(qapp: QApplication) -> None:
    dot_fresh = BadgeDot("fresh", "ERC passed")
    assert dot_fresh.isHidden() is False
    assert dot_fresh.toolTip() == "ERC passed"
    dot_none = BadgeDot(None, "")
    assert dot_none.isHidden() is True


def test_main_window_contract_no_menubar_sidebar_wizard_or_modals(
    qapp: QApplication, tmp_path: Path
) -> None:
    repo = LauncherRepository(tmp_path / "launcher.db")
    try:
        repo.upsert_tool("kicad", "KiCad", "/usr/bin/kicad", is_pipeline_tool=True, installed=True)
        repo.record_recent("kicad", "/tmp/a.kicad_pro", "Board A")
        repo.pin_item("p1", "kicad", "/tmp/a.kicad_pro", "Board A")
        repo.add_template("t1", "kicad", "2-Layer Template", "/tmp/tpl")

        window = LauncherMainWindow(repository=repo, daemon_online=False)
        window.show()
        qapp.processEvents()

        assert window.menuBar().isVisible() is False
        assert window.search_input.isVisible() is True
        assert window.section_titles() == ["Recents", "Pinned", "Templates"]
        assert window.action_strip.isHidden() is True
        assert window.settings_panel.tab_titles() == ["General", "Tools", "Projects", "About"]
        assert window.findChildren(QDialog) == []
        assert window.findChildren(QMessageBox) == []

        for action in window.palette_actions():
            assert action.action_id in window.visible_action_buttons
            btn = window.visible_action_buttons[action.action_id]
            if not btn.isEnabled():
                assert btn.toolTip().strip() != ""
        window.close()
    finally:
        repo.close()


def test_action_strip_shows_when_stale_count_positive(qapp: QApplication, tmp_path: Path) -> None:
    repo = LauncherRepository(tmp_path / "launcher.db")
    try:
        window = LauncherMainWindow(repository=repo, daemon_online=True)
        window.update_action_context(stale_count=3, is_running=False, can_snapshot=False, can_publish=False)
        assert window.action_strip.isHidden() is False
        assert "Run stale (3)" in window.action_strip.run_stale_button.text()
        window.update_action_context(stale_count=0, is_running=False, can_snapshot=False, can_publish=False)
        assert window.action_strip.isHidden() is True
        window.close()
    finally:
        repo.close()
