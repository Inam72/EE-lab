"""Step 0 timing acceptance tests for Bit 2 Launcher UI.

Budgets:
  - Cold app start (no daemon): <= 2000 ms p50 to interactive ready
  - Search box focusable: <= 10 ms
  - Warm launcher (daemon running, no window): <= 200 ms p50
  - Warm UI reopen (hidden in tray -> shown): <= 50 ms p50
"""

from __future__ import annotations

import os
import statistics
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from eelab.launcher.db.repository import LauncherRepository
from eelab.launcher.ui.main_window import LauncherMainWindow


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def test_step0_cold_start_and_interactive_ready_budget(qapp: QApplication, tmp_path: Path) -> None:
    samples_ms: list[float] = []
    focus_samples_ms: list[float] = []
    for i in range(3):
        t0 = time.perf_counter_ns()
        repo = LauncherRepository(tmp_path / f"cold_{i}.db")
        try:
            window = LauncherMainWindow(repository=repo, daemon_online=False)
            window.timings.process_start_ns = t0
            window.show()
            qapp.processEvents()
            timings = window.mark_interactive_ready()
            wall_ms = (time.perf_counter_ns() - t0) / 1_000_000.0
            samples_ms.append(max(wall_ms, timings.interactive_ready_ms))
            focus_samples_ms.append(timings.search_focusable_ms)
            assert window.isVisible() is True
            window.close()
        finally:
            repo.close()

    assert statistics.median(samples_ms) <= 2000.0
    assert statistics.median(focus_samples_ms) <= 10.0


def test_step0_warm_launcher_budget(qapp: QApplication, tmp_path: Path) -> None:
    repo = LauncherRepository(tmp_path / "warm.db")
    try:
        samples_ms: list[float] = []
        for _ in range(5):
            t0 = time.perf_counter_ns()
            window = LauncherMainWindow(repository=repo, daemon_online=True)
            window.show()
            qapp.processEvents()
            window.mark_interactive_ready()
            samples_ms.append((time.perf_counter_ns() - t0) / 1_000_000.0)
            window.close()
        assert statistics.median(samples_ms) <= 200.0
    finally:
        repo.close()


def test_step0_warm_reopen_from_tray_budget(qapp: QApplication, tmp_path: Path) -> None:
    repo = LauncherRepository(tmp_path / "reopen.db")
    try:
        window = LauncherMainWindow(repository=repo, daemon_online=True)
        window.show()
        qapp.processEvents()
        samples_ms: list[float] = []
        for _ in range(5):
            window.hide()
            qapp.processEvents()
            t0 = time.perf_counter_ns()
            reopen_ms = window.reopen_from_tray()
            qapp.processEvents()
            wall_ms = (time.perf_counter_ns() - t0) / 1_000_000.0
            samples_ms.append(max(reopen_ms, wall_ms))
        assert statistics.median(samples_ms) <= 50.0
        window.close()
    finally:
        repo.close()
