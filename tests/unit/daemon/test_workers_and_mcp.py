from pathlib import Path

import pytest

from eelab.daemon.mcp.server import MCPServer
from eelab.daemon.state.db import DaemonDB
from eelab.daemon.workers.matlab_worker import MatlabEngineWorker, MatlabUnavailableError
from eelab.daemon.workers.python_worker import (
    DEFAULT_IDLE_TIMEOUT_S,
    PRELOAD_MODULES,
    PythonWarmWorker,
)


def test_python_warm_worker_contract() -> None:
    assert DEFAULT_IDLE_TIMEOUT_S == 1800.0
    for mod in ("numpy", "scipy", "pint", "sympy", "spicelib"):
        assert mod in PRELOAD_MODULES
    worker = PythonWarmWorker()
    assert not worker.is_running
    worker.cancel()


def test_matlab_worker_reports_unavailable_cleanly() -> None:
    worker = MatlabEngineWorker()
    if not worker.available:
        with pytest.raises(MatlabUnavailableError):
            worker.start()


def test_mcp_server_compact_tools_and_approval(tmp_path: Path) -> None:
    db = DaemonDB(tmp_path / "daemon.db")
    try:
        server = MCPServer(db=db, session_id="sess-1", client_name="test-client")
        tools = server.list_tools()
        assert "get_status" in tools
        assert "run_stage" in tools

        # Write/execute tool requires explicit approval
        denied = server.call_tool(
            "run_stage", {"project_id": "p1", "stage_name": "erc"}, approved=False
        )
        assert denied["ok"] is False

        status = server.call_tool("get_status", {}, approved=True)
        assert status["ok"] is True
    finally:
        db.close()
