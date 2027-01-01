"""Stdio MCP server with compact tools, structured errors, idempotency, and session approval."""

from __future__ import annotations

import ast
import json
import operator
import sys
import uuid
from collections.abc import Mapping
from enum import StrEnum
from pathlib import Path

from eelab.daemon.state.db import DaemonDB


class MCPErrorCode(StrEnum):
    """Structured MCP error codes."""

    PROJECT_NOT_FOUND = "PROJECT_NOT_FOUND"
    STAGE_NOT_FOUND = "STAGE_NOT_FOUND"
    STAGE_BLOCKED = "STAGE_BLOCKED"
    STAGE_RUNNING = "STAGE_RUNNING"
    APPROVAL_REQUIRED = "APPROVAL_REQUIRED"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    TOOL_NOT_INSTALLED = "TOOL_NOT_INSTALLED"
    FILE_NOT_FOUND = "FILE_NOT_FOUND"
    INVALID_ARGUMENT = "INVALID_ARGUMENT"
    INTERNAL_ERROR = "INTERNAL_ERROR"


COMPACT_TOOLS: tuple[str, ...] = (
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
    # Backward-compatible Bit 1 aliases
    "get_status",
    "list_stages",
    "search_entities",
)

APPROVAL_REQUIRED_TOOLS: frozenset[str] = frozenset({"run_stage", "cancel_stage"})

_SAFE_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
}


def _safe_eval_expr(expr: str) -> float:
    """Evaluate simple arithmetic expressions safely without eval()."""
    node = ast.parse(expr, mode="eval").body

    def _eval(n: ast.AST) -> float:
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return float(n.value)
        if isinstance(n, ast.BinOp) and type(n.op) in _SAFE_OPS:
            return float(_SAFE_OPS[type(n.op)](_eval(n.left), _eval(n.right)))  # type: ignore[operator]
        if isinstance(n, ast.UnaryOp) and type(n.op) in _SAFE_OPS:
            return float(_SAFE_OPS[type(n.op)](_eval(n.operand)))  # type: ignore[operator]
        raise ValueError(f"Unsupported expression node: {type(n).__name__}")

    return _eval(node)


class MCPServer:
    """Compact offline stdio MCP server backed by daemon.db."""

    def __init__(self, db: DaemonDB, session_id: str, client_name: str) -> None:
        self._db = db
        self._session_id = session_id
        self._client_name = client_name
        self._session_approved = False
        self._idempotency_cache: dict[tuple[str, str, str], str] = {}
        self._event_seq = 0
        self._db.upsert_mcp_session(session_id, client_name)

    def approve_session(self) -> None:
        """Grant action-tool approval for this session only (non-persistent)."""
        self._session_approved = True
        self._db.append_audit("MCP_APPROVAL_GRANTED", self._session_id, {"scope": "session"})

    def disconnect(self) -> None:
        """Expire session approvals on disconnect/reconnect."""
        self._session_approved = False

    def list_tools(self) -> tuple[str, ...]:
        return COMPACT_TOOLS

    def _next_event(self) -> int:
        self._event_seq += 1
        return self._event_seq

    def _err(self, code: MCPErrorCode, message: str) -> dict[str, object]:
        return {
            "ok": False,
            "error_code": code.value,
            "error": message,
            "next_event_id": self._event_seq,
        }

    def _ok(self, result: dict[str, object]) -> dict[str, object]:
        return {
            "ok": True,
            "result": result,
            "next_event_id": self._next_event(),
        }

    def call_tool(
        self,
        tool_name: str,
        args: Mapping[str, object],
        approved: bool | None = None,
    ) -> dict[str, object]:
        self._db.upsert_mcp_session(self._session_id, self._client_name)
        if tool_name not in COMPACT_TOOLS:
            return self._err(MCPErrorCode.INVALID_ARGUMENT, f"Unknown MCP tool: {tool_name}")

        effective_approved = self._session_approved if approved is None else approved
        if tool_name in APPROVAL_REQUIRED_TOOLS:
            if not effective_approved:
                self._db.append_audit("MCP_APPROVAL_DENIED", self._session_id, {"tool": tool_name})
                return self._err(
                    MCPErrorCode.APPROVAL_REQUIRED,
                    f"Approval required for tool: {tool_name}",
                )
            self._db.append_audit("MCP_APPROVAL_GRANTED", self._session_id, {"tool": tool_name})

        self._db.append_audit("MCP_TOOL_CALLED", self._session_id, {"tool": tool_name})

        if tool_name == "list_projects":
            return self._ok({"projects": []})

        if tool_name in ("project_status", "get_status", "list_stages"):
            project_id = str(args.get("project_id", ""))
            stages = self._db.list_stages(project_id) if project_id else []
            return self._ok({"project_id": project_id, "stages": stages})

        if tool_name == "stage_detail":
            project_id = str(args.get("project_id", ""))
            stage_name = str(args.get("stage_name", ""))
            for s in self._db.list_stages(project_id):
                if str(s["stage_name"]) == stage_name:
                    return self._ok({"stage": s})
            return self._err(MCPErrorCode.STAGE_NOT_FOUND, f"Stage not found: {stage_name}")

        if tool_name == "run_stage":
            project_id = str(args.get("project_id", ""))
            stage_name = str(args.get("stage_name", ""))
            cfp = str(args.get("content_fingerprint", ""))
            key = (project_id, stage_name, cfp)
            if cfp and key in self._idempotency_cache:
                return self._ok(
                    {
                        "run_id": self._idempotency_cache[key],
                        "deduplicated": True,
                        "stage_name": stage_name,
                    }
                )
            run_id = str(uuid.uuid4())
            if cfp:
                self._idempotency_cache[key] = run_id
            return self._ok({"run_id": run_id, "deduplicated": False, "stage_name": stage_name})

        if tool_name == "cancel_stage":
            return self._ok({"cancelled": True, "stage_name": str(args.get("stage_name", ""))})

        if tool_name in ("entities", "search_entities"):
            query = str(args.get("query", ""))
            return self._ok({"hits": self._db.search_entities(query) if query else []})

        if tool_name == "file_meta":
            target = Path(str(args.get("path", "")))
            if not target.exists():
                return self._err(MCPErrorCode.FILE_NOT_FOUND, f"File not found: {target}")
            st = target.stat()
            return self._ok({"path": target.name, "size_bytes": st.st_size})

        if tool_name == "file_content":
            target = Path(str(args.get("path", "")))
            if not target.exists():
                return self._err(MCPErrorCode.FILE_NOT_FOUND, f"File not found: {target}")
            text = target.read_text(encoding="utf-8", errors="replace")[:1024]
            return self._ok({"path": target.name, "content": text})

        if tool_name == "calc":
            expr = str(args.get("expr", "0"))
            try:
                value = _safe_eval_expr(expr)
            except (SyntaxError, ValueError, ZeroDivisionError) as exc:
                return self._err(MCPErrorCode.INVALID_ARGUMENT, str(exc))
            return self._ok({"expr": expr, "value": value})

        if tool_name == "lint":
            return self._ok({"findings": []})

        if tool_name == "params":
            return self._ok({"params": {}})

        if tool_name == "workspaces":
            return self._ok({"workspaces": []})

        if tool_name == "datasheet_lookup":
            return self._ok({"part": str(args.get("part", "")), "results": []})

        return self._err(MCPErrorCode.INTERNAL_ERROR, f"Unhandled tool: {tool_name}")

    def handle_stdio_line(self, line: str) -> str:
        """Process one newline-delimited JSON-RPC style request safely."""
        try:
            decoded = json.loads(line)
        except json.JSONDecodeError as exc:
            return json.dumps(self._err(MCPErrorCode.INVALID_ARGUMENT, f"Malformed JSON: {exc}"))
        if not isinstance(decoded, dict):
            return json.dumps(self._err(MCPErrorCode.INVALID_ARGUMENT, "Request must be an object"))
        tool = decoded.get("tool")
        raw_args = decoded.get("args", {})
        if not isinstance(tool, str) or not isinstance(raw_args, dict):
            return json.dumps(self._err(MCPErrorCode.INVALID_ARGUMENT, "Invalid tool or args"))
        return json.dumps(self.call_tool(tool, raw_args), separators=(",", ":"))

    def serve_stdio(self) -> None:
        """Run stdio request/response loop (no network)."""
        for line in sys.stdin:
            stripped = line.strip()
            if not stripped:
                continue
            sys.stdout.write(self.handle_stdio_line(stripped) + "\n")
            sys.stdout.flush()
