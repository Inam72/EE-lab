"""Stdio MCP server with explicit approval gating and session persistence."""

from __future__ import annotations

from collections.abc import Mapping

from eelab.daemon.state.db import DaemonDB

COMPACT_TOOLS: tuple[str, ...] = (
    "get_status",
    "list_stages",
    "run_stage",
    "cancel_stage",
    "search_entities",
)

APPROVAL_REQUIRED_TOOLS: frozenset[str] = frozenset({"run_stage", "cancel_stage"})


class MCPServer:
    """Compact offline MCP tool dispatcher backed by daemon.db."""

    def __init__(self, db: DaemonDB, session_id: str, client_name: str) -> None:
        self._db = db
        self._session_id = session_id
        self._client_name = client_name
        self._db.upsert_mcp_session(session_id, client_name)

    def list_tools(self) -> tuple[str, ...]:
        return COMPACT_TOOLS

    def call_tool(
        self,
        tool_name: str,
        args: Mapping[str, object],
        approved: bool = False,
    ) -> dict[str, object]:
        self._db.upsert_mcp_session(self._session_id, self._client_name)
        if tool_name not in COMPACT_TOOLS:
            return {"ok": False, "error": f"Unknown MCP tool: {tool_name}"}

        if tool_name in APPROVAL_REQUIRED_TOOLS:
            if not approved:
                self._db.append_audit(
                    "MCP_APPROVAL_DENIED",
                    self._session_id,
                    {"tool": tool_name},
                )
                return {"ok": False, "error": f"Approval required for tool: {tool_name}"}
            self._db.append_audit(
                "MCP_APPROVAL_GRANTED",
                self._session_id,
                {"tool": tool_name},
            )

        self._db.append_audit("MCP_TOOL_CALLED", self._session_id, {"tool": tool_name})

        if tool_name == "get_status":
            project_id = str(args.get("project_id", ""))
            stages = self._db.list_stages(project_id) if project_id else []
            return {"ok": True, "result": {"stages": stages}}

        if tool_name == "list_stages":
            project_id = str(args.get("project_id", ""))
            return {"ok": True, "result": {"stages": self._db.list_stages(project_id)}}

        if tool_name == "search_entities":
            query = str(args.get("query", ""))
            return {"ok": True, "result": {"hits": self._db.search_entities(query)}}

        return {"ok": True, "result": {"accepted": True, "tool": tool_name}}
