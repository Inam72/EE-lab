"""Process entry point for eelab-ui (Bit 2 launcher)."""

from __future__ import annotations

import logging
import sys
import time
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from eelab.launcher.db.daemon_reader import read_daemon_badges
from eelab.launcher.db.repository import LauncherRepository
from eelab.launcher.db.schema import default_launcher_db_path
from eelab.launcher.ipc.client import DaemonIpcClient
from eelab.launcher.ui.main_window import LauncherMainWindow

logger = logging.getLogger(__name__)


def _default_daemon_db_path() -> Path:
    return Path.home() / "ee-lab" / "daemon.db"


def create_app_and_window(
    db_path: Path | None = None,
    daemon_db_path: Path | None = None,
) -> tuple[QApplication, LauncherMainWindow]:
    """Construct the QApplication and LauncherMainWindow without blocking startup."""
    start_ns = time.perf_counter_ns()
    app = QApplication.instance()
    if app is None:
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
        app = QApplication(sys.argv)
    if not isinstance(app, QApplication):
        raise TypeError(f"Expected QApplication instance, got {type(app).__name__}")

    repo = LauncherRepository(db_path or default_launcher_db_path())
    ipc = DaemonIpcClient()
    show_resp = ipc.show_ui()
    daemon_online = show_resp.ok

    window = LauncherMainWindow(
        repository=repo,
        ipc_client=ipc,
        daemon_online=daemon_online,
    )
    window.timings.process_start_ns = start_ns

    if not daemon_online:
        snapshot = read_daemon_badges(daemon_db_path or _default_daemon_db_path())
        for badge in snapshot.badges.values():
            window.apply_badge_update(badge)

    return app, window


def main() -> int:
    """Launch eelab-ui."""
    logging.basicConfig(level=logging.INFO)
    app, window = create_app_and_window()
    window.show()
    window.mark_interactive_ready()
    logger.info(
        "eelab-ui ready in %.2f ms (search focus: %.2f ms)",
        window.timings.interactive_ready_ms,
        window.timings.search_focusable_ms,
    )
    return int(app.exec())


if __name__ == "__main__":
    raise SystemExit(main())
