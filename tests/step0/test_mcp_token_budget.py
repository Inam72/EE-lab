import json
from pathlib import Path

from eelab.daemon.mcp.server import MCPServer
from eelab.daemon.state.db import DaemonDB

MAX_TOKENS_ESTIMATE = 400


def test_step0_mcp_compact_tool_token_budget(tmp_path: Path) -> None:
    db = DaemonDB(tmp_path / "daemon.db")
    try:
        db.upsert_project("p1", "Demo", tmp_path)
        srv = MCPServer(db=db, session_id="budget-1", client_name="step0")
        for tool in ("list_projects", "project_status", "calc", "lint", "params", "workspaces"):
            resp = srv.call_tool(tool, {"project_id": "p1", "expr": "10*1000"})
            serialized = json.dumps(resp, separators=(",", ":"))
            est_tokens = len(serialized) / 4.0
            assert est_tokens <= MAX_TOKENS_ESTIMATE, f"{tool} exceeded budget: {est_tokens:.1f}"
    finally:
        db.close()
