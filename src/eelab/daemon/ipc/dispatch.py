"""Command dispatcher for daemon IPC commands."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping

from eelab.daemon.state.db import DaemonDB

log = logging.getLogger(__name__)


class CommandDispatcher:
    """Routes validated IPC commands and records accepted commands in audit_log."""

    def __init__(
        self,
        db: DaemonDB,
        on_show_ui: Callable[[], dict[str, object]] | None = None,
        on_run_stage: Callable[[Mapping[str, object]], dict[str, object]] | None = None,
        on_cancel_stage: Callable[[Mapping[str, object]], dict[str, object]] | None = None,
        on_get_status: Callable[[Mapping[str, object]], dict[str, object]] | None = None,
        on_shutdown: Callable[[], None] | None = None,
    ) -> None:
        self._db = db
        self._on_show_ui = on_show_ui
        self._on_run_stage = on_run_stage
        self._on_cancel_stage = on_cancel_stage
        self._on_get_status = on_get_status
        self._on_shutdown = on_shutdown

    def dispatch(
        self, command: str, payload: Mapping[str, object], actor: str = "ipc-client"
    ) -> dict[str, object]:
        """Execute a validated command and append an audit_log entry."""
        self._db.append_audit("COMMAND_ACCEPTED", actor, {"command": command})

        if command == "ping":
            return {"ok": True, "result": {"pong": True}}

        if command == "show_ui":
            if self._on_show_ui is not None:
                return {"ok": True, "result": self._on_show_ui()}
            return {"ok": True, "result": {"shown": True}}

        if command == "get_status":
            if self._on_get_status is not None:
                return {"ok": True, "result": self._on_get_status(payload)}
            project_id = str(payload.get("project_id", ""))
            stages = self._db.list_stages(project_id) if project_id else []
            return {"ok": True, "result": {"stages": stages, "running": True}}

        if command == "run_stage":
            if self._on_run_stage is None:
                return {"ok": False, "error": "run_stage handler not configured"}
            return {"ok": True, "result": self._on_run_stage(payload)}

        if command == "cancel_stage":
            if self._on_cancel_stage is None:
                return {"ok": False, "error": "cancel_stage handler not configured"}
            return {"ok": True, "result": self._on_cancel_stage(payload)}

        if command == "lease_port":
            project_id = str(payload.get("project_id", "default"))
            stage_name = str(payload.get("stage_name", "port"))
            raw_gen = payload.get("generation", 0)
            generation = int(raw_gen) if isinstance(raw_gen, (int, str)) else 0
            holder_id = str(payload.get("holder_id", actor))
            raw_ttl = payload.get("ttl_s", 60.0)
            ttl_s = float(raw_ttl) if isinstance(raw_ttl, (int, float, str)) else 60.0
            granted = self._db.lease_generation(
                project_id, stage_name, generation, holder_id, ttl_s
            )
            self._db.append_audit(
                "PORT_LEASED",
                actor,
                {"project_id": project_id, "stage_name": stage_name, "granted": granted},
            )
            return {"ok": True, "result": {"granted": granted}}

        if command == "release_port":
            project_id = str(payload.get("project_id", "default"))
            stage_name = str(payload.get("stage_name", "port"))
            raw_gen = payload.get("generation", 0)
            generation = int(raw_gen) if isinstance(raw_gen, (int, str)) else 0
            holder_id = str(payload.get("holder_id", actor))
            released = self._db.release_lease(project_id, stage_name, generation, holder_id)
            self._db.append_audit(
                "PORT_RELEASED",
                actor,
                {"project_id": project_id, "stage_name": stage_name, "released": released},
            )
            return {"ok": True, "result": {"released": released}}

        if command == "shutdown":
            log.info("IPC shutdown requested by %s", actor)
            if self._on_shutdown is not None:
                self._on_shutdown()
            return {"ok": True, "result": {"shutting_down": True}}

        return {"ok": False, "error": f"Unhandled command: {command}"}
