r"""Launcher-side IPC client for \\.\pipe\eelab-{user} (Bit 1's protocol).

Aligned to Bit 1's wire format (`src/eelab/daemon/ipc/protocol.py`):
  - 4-byte little-endian (<I) length-prefixed UTF-8 JSON frames
  - Request:  {"command": "<cmd>", "payload": {...}}
  - Response: {"ok": true, "result": {...}} | {"ok": false, "error": "..."}

Never silently fakes success when the daemon is dead.
"""

from __future__ import annotations

import getpass
import json
import logging
import os
import struct
from collections.abc import Callable

from eelab.daemon.ipc.protocol import HEADER_FMT, HEADER_SIZE, ProtocolError, encode_frame
from eelab.launcher.contracts import BadgeState, BadgeUpdate, IpcMessage, IpcTransport

logger = logging.getLogger(__name__)

_VALID_BADGE_STATES: frozenset[str] = frozenset({"fresh", "stale", "failed", "never", "unknown"})
_SUCCESSFUL_STAGE_STATES: frozenset[str] = frozenset(
    {"succeeded", "complete", "passed", "pass"}
)


def pipe_name_for_user(username: str | None = None) -> str:
    """Return the Windows named pipe path for the given (or current) user."""
    user = username or os.environ.get("USERNAME") or getpass.getuser()
    return rf"\\.\pipe\eelab-{user}"


class NamedPipeTransport:
    """Standard-library file-handle transport for Windows named pipes.

    Uses Bit 1's 4-byte little-endian length-prefixed framing.
    On non-Windows platforms, raises ConnectionRefusedError explicitly rather
    than pretending a daemon is connected.
    """

    def __init__(self, pipe_path: str) -> None:
        self._pipe_path = pipe_path

    def send_and_receive(self, payload: bytes, timeout_s: float) -> bytes:
        del timeout_s
        if os.name != "nt":
            raise ConnectionRefusedError(
                f"Windows named pipe '{self._pipe_path}' is unavailable on {os.name}"
            )
        with open(self._pipe_path, "r+b", buffering=0) as pipe:
            pipe.write(payload)
            header = pipe.read(HEADER_SIZE)
            if len(header) != HEADER_SIZE:
                raise ProtocolError("Incomplete IPC response header from named pipe")
            (length,) = struct.unpack(HEADER_FMT, header)
            body = pipe.read(length)
            if len(body) != length:
                raise ProtocolError("Incomplete IPC response body from named pipe")
            return body

    def close(self) -> None:
        return None


class DaemonIpcClient:
    """Consumer client for the EE Lab daemon IPC named pipe."""

    def __init__(
        self,
        pipe_path: str | None = None,
        transport: IpcTransport | None = None,
        on_badge_update: Callable[[BadgeUpdate], None] | None = None,
        timeout_s: float = 0.5,
    ) -> None:
        self.pipe_path = pipe_path or pipe_name_for_user()
        self._transport: IpcTransport = transport or NamedPipeTransport(self.pipe_path)
        self._on_badge_update = on_badge_update
        self._timeout_s = timeout_s
        self.is_connected: bool = False

    def close(self) -> None:
        self._transport.close()
        self.is_connected = False

    def show_ui(self) -> IpcMessage:
        return self._send("show_ui", {})

    def run_stage(self, project_id: str, stage_name: str) -> IpcMessage:
        return self._send("run_stage", {"project_id": project_id, "stage_name": stage_name})

    def cancel_stage(self, project_id: str, stage_name: str) -> IpcMessage:
        return self._send("cancel_stage", {"project_id": project_id, "stage_name": stage_name})

    def get_status(self, project_id: str = "") -> IpcMessage:
        payload: dict[str, object] = {"project_id": project_id} if project_id else {}
        message = self._send("get_status", payload)
        if message.ok:
            raw_result = message.payload.get("result")
            container = raw_result if isinstance(raw_result, dict) else message.payload
            raw_items = container.get("stages") or container.get("badges")
            if isinstance(raw_items, list):
                for entry in raw_items:
                    if isinstance(entry, dict):
                        self.handle_badge_event(entry)
        return message

    def handle_badge_event(self, event: dict[str, object]) -> BadgeUpdate:
        raw_state = str(event.get("state", "unknown")).lower()
        is_stale = bool(event.get("stale", False))
        if is_stale:
            state: BadgeState = "stale"
        elif raw_state in _SUCCESSFUL_STAGE_STATES:
            state = "fresh"
        elif raw_state in _VALID_BADGE_STATES:
            state = raw_state  # type: ignore[assignment]  # validated against _VALID_BADGE_STATES
        else:
            state = "unknown"
        detail = str(event.get("detail") or event.get("deterministic_badge") or "")
        update = BadgeUpdate(
            project_id=str(event.get("project_id", "")),
            stage_name=str(event.get("stage_name", "")),
            state=state,
            detail=detail,
        )
        if self._on_badge_update is not None:
            self._on_badge_update(update)
        return update

    def _send(self, command: str, payload: dict[str, object]) -> IpcMessage:
        frame = encode_frame({"command": command, "payload": payload})
        try:
            raw = self._transport.send_and_receive(frame, timeout_s=self._timeout_s)
        except (OSError, ConnectionError, ProtocolError) as exc:
            self.is_connected = False
            logger.warning("IPC command '%s' failed on %s: %s", command, self.pipe_path, exc)
            return IpcMessage(
                ok=False,
                message_type="error",
                payload={"command": command},
                error="daemon_offline",
            )

        body = raw
        if len(raw) >= HEADER_SIZE:
            (maybe_len,) = struct.unpack(HEADER_FMT, raw[:HEADER_SIZE])
            if maybe_len == len(raw) - HEADER_SIZE:
                body = raw[HEADER_SIZE:]

        try:
            decoded = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            self.is_connected = False
            logger.warning("IPC response decode failed for '%s': %s", command, exc)
            return IpcMessage(
                ok=False,
                message_type="error",
                payload={"command": command},
                error="invalid_response",
            )

        if not isinstance(decoded, dict):
            self.is_connected = False
            return IpcMessage(
                ok=False,
                message_type="error",
                payload={"command": command},
                error="invalid_response",
            )

        self.is_connected = True
        return IpcMessage(
            ok=bool(decoded.get("ok", False)),
            message_type=str(decoded.get("type", command)),
            payload=decoded,
            error=str(decoded["error"]) if "error" in decoded and decoded["error"] is not None else None,
        )
