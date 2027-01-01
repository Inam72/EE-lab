import json
from pathlib import Path

from eelab.daemon.mcp.server import COMPACT_TOOLS, MCPErrorCode, MCPServer
from eelab.daemon.state.db import DaemonDB


def test_mcp_error_enum_complete() -> None:
    expected = {
        "PROJECT_NOT_FOUND",
        "STAGE_NOT_FOUND",
        "STAGE_BLOCKED",
        "STAGE_RUNNING",
        "APPROVAL_REQUIRED",
        "PERMISSION_DENIED",
        "TOOL_NOT_INSTALLED",
        "FILE_NOT_FOUND",
        "INVALID_ARGUMENT",
        "INTERNAL_ERROR",
    }
    assert {e.value for e in MCPErrorCode} == expected


def test_mcp_approval_expiry_idempotency_and_cursor(tmp_path: Path) -> None:
    db = DaemonDB(tmp_path / "daemon.db")
    try:
        db.upsert_project("p1", "Demo", tmp_path)
        db.upsert_stage("p1", "erc", auto=True)
        srv = MCPServer(db=db, session_id="s-1", client_name="pytest")

        for tool in (
            "list_projects",
            "project_status",
            "stage_detail",
            "run_stage",
            "cancel_stage",
            "entities",
            "file_meta",
            "file_content",
            "calc",
            "lint",
            "params",
            "workspaces",
            "datasheet_lookup",
        ):
            assert tool in COMPACT_TOOLS

        # First run_stage without approval -> APPROVAL_REQUIRED
        denied = srv.call_tool("run_stage", {"project_id": "p1", "stage_name": "erc"})
        assert denied["ok"] is False
        assert denied["error_code"] == "APPROVAL_REQUIRED"

        # Approve session -> action succeeds and is idempotent by content_fingerprint
        srv.approve_session()
        r1 = srv.call_tool(
            "run_stage",
            {"project_id": "p1", "stage_name": "erc", "content_fingerprint": "abc123"},
        )
        r2 = srv.call_tool(
            "run_stage",
            {"project_id": "p1", "stage_name": "erc", "content_fingerprint": "abc123"},
        )
        assert r1["ok"] is True
        assert r2["ok"] is True
        assert r1["result"]["run_id"] == r2["result"]["run_id"]
        assert r2["result"]["deduplicated"] is True

        # Incremental cursor
        assert "next_event_id" in r1
        events = srv.call_tool("list_projects", {"since_event_id": 0})
        assert events["ok"] is True
        assert "next_event_id" in events

        # Disconnect clears session approvals
        srv.disconnect()
        denied_after = srv.call_tool("run_stage", {"project_id": "p1", "stage_name": "erc"})
        assert denied_after["ok"] is False
        assert denied_after["error_code"] == "APPROVAL_REQUIRED"

        # Malformed stdio line -> structured error, no crash
        bad = json.loads(srv.handle_stdio_line("{not-json"))
        assert bad["ok"] is False
        assert bad["error_code"] == "INVALID_ARGUMENT"
    finally:
        db.close()
