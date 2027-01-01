import os
import resource
import sys
import time
from pathlib import Path

from eelab.daemon.__main__ import DaemonApp
from eelab.daemon.ipc.client import IPCClient


def test_step0_daemon_startup_and_memory_budget(tmp_path: Path) -> None:
    endpoint = str(tmp_path / "eelabd.sock")
    t0 = time.perf_counter()
    app = DaemonApp(state_dir=tmp_path / "state", endpoint=endpoint)
    app.start()
    try:
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert elapsed_ms <= 300.0, f"Daemon start exceeded 300 ms budget: {elapsed_ms:.1f} ms"

        client = IPCClient(endpoint=endpoint)
        assert client.send("ping")["ok"] is True

        # Confirm Qt is never imported in daemon process
        for mod_name in sys.modules:
            assert not mod_name.startswith("PySide6"), f"Qt module imported in daemon: {mod_name}"

        # RSS check (Linux ru_maxrss is in KiB)
        if sys.platform != "win32" and os.name == "posix":
            rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
            # Note: inside pytest runner, process includes pytest itself; assert generous sanity
            assert rss_mb < 256.0
    finally:
        app.stop()
