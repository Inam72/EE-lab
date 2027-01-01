"""eelabd daemon process entry point (Qt-free, stdlib-only)."""

from __future__ import annotations

import argparse
import logging
import os
import threading
from pathlib import Path

from eelab.daemon.ipc.dispatch import CommandDispatcher
from eelab.daemon.ipc.server import IPCServer, default_endpoint
from eelab.daemon.scheduler.scheduler import StageScheduler
from eelab.daemon.state.db import DaemonDB

log = logging.getLogger("eelabd")


def default_state_dir() -> Path:
    """Resolve user state directory from env or Path.home() (never hardcoded)."""
    env_dir = os.environ.get("EELAB_STATE_DIR")
    if env_dir:
        return Path(env_dir)
    return Path.home() / "ee-lab"


class DaemonApp:
    """Lightweight Qt-free daemon lifecycle coordinator."""

    def __init__(self, state_dir: Path, endpoint: str) -> None:
        self._state_dir = state_dir
        self._endpoint = endpoint
        self._stop_event = threading.Event()
        self._db = DaemonDB(state_dir / "daemon.db")
        self._scheduler = StageScheduler(self._db, state_dir / "staging")
        self._dispatcher = CommandDispatcher(
            db=self._db,
            on_shutdown=self._stop_event.set,
        )
        self._server = IPCServer(endpoint=endpoint, dispatcher=self._dispatcher, db=self._db)

    @property
    def db(self) -> DaemonDB:
        return self._db

    @property
    def scheduler(self) -> StageScheduler:
        return self._scheduler

    def start(self) -> None:
        self._scheduler.recover_on_startup()
        self._server.start()
        self._db.append_audit("DAEMON_STARTED", "eelabd", {"endpoint": self._endpoint})

    def stop(self) -> None:
        self._stop_event.set()
        self._server.stop()
        self._db.append_audit("DAEMON_STOPPED", "eelabd", {})
        self._db.close()

    def wait_until_stopped(self) -> None:
        self._stop_event.wait()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="eelabd", description="EE Lab daemon core")
    parser.add_argument("--state-dir", type=Path, default=default_state_dir())
    parser.add_argument("--endpoint", type=str, default=default_endpoint())
    parser.add_argument("--check", action="store_true", help="Initialize and exit immediately")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    app = DaemonApp(state_dir=args.state_dir, endpoint=args.endpoint)
    app.start()
    try:
        if not args.check:
            app.wait_until_stopped()
    except KeyboardInterrupt:
        log.info("Interrupted; shutting down eelabd")
    finally:
        app.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
