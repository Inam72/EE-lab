"""Unit tests for launcher-side IPC client (Bit 1 length-prefixed protocol)."""

from __future__ import annotations

import json
from collections.abc import Callable

from eelab.daemon.ipc.protocol import decode_frame
from eelab.launcher.contracts import BadgeUpdate, IpcMessage
from eelab.launcher.ipc.client import DaemonIpcClient, pipe_name_for_user
from eelab.launcher.ui.theme import BADGE_COLORS


class FakeTransport:
    """In-memory fake matching Bit 1 length-prefixed IPC framing."""

    def __init__(self, responses: list[dict[str, object]] | None = None, fail_connect: bool = False) -> None:
        self.responses = list(responses or [])
        self.sent: list[dict[str, object]] = []
        self.fail_connect = fail_connect
        self.closed = False

    def send_and_receive(self, payload: bytes, timeout_s: float) -> bytes:
        del timeout_s
        if self.fail_connect:
            raise ConnectionRefusedError("daemon pipe unavailable")
        decoded = decode_frame(payload)
        self.sent.append(decoded)
        if self.responses:
            return json.dumps(self.responses.pop(0)).encode("utf-8")
        return json.dumps({"ok": True, "result": {}}).encode("utf-8")

    def close(self) -> None:
        self.closed = True


def test_pipe_name_matches_bit1_format() -> None:
    assert pipe_name_for_user("alice") == r"\\.\pipe\eelab-alice"


def test_send_show_ui_and_stage_commands() -> None:
    transport = FakeTransport(
        responses=[
            {"ok": True, "result": {"shown": True}},
            {"ok": True, "result": {"run_id": "r-1"}},
            {"ok": True, "result": {"cancelled": True}},
            {
                "ok": True,
                "result": {
                    "stages": [
                        {
                            "project_id": "proj-1",
                            "stage_name": "erc",
                            "state": "fresh",
                            "stale": False,
                            "deterministic_badge": "pass",
                        }
                    ],
                    "running": True,
                },
            },
        ]
    )
    received: list[BadgeUpdate] = []
    client = DaemonIpcClient(
        pipe_path=pipe_name_for_user("alice"),
        transport=transport,
        on_badge_update=received.append,
    )
    assert client.show_ui().ok is True
    assert client.run_stage("proj-1", "erc").ok is True
    assert client.cancel_stage("proj-1", "erc").ok is True
    status: IpcMessage = client.get_status("proj-1")
    assert status.ok is True
    assert len(received) == 1
    assert received[0].project_id == "proj-1"
    assert received[0].stage_name == "erc"
    assert received[0].state == "fresh"
    assert [m["command"] for m in transport.sent] == [
        "show_ui",
        "run_stage",
        "cancel_stage",
        "get_status",
    ]


def test_daemon_offline_reports_disconnected_without_silent_pass() -> None:
    transport = FakeTransport(fail_connect=True)
    client = DaemonIpcClient(pipe_path=pipe_name_for_user("alice"), transport=transport)
    resp = client.get_status()
    assert resp.ok is False
    assert resp.error == "daemon_offline"
    assert client.is_connected is False


def test_badge_callback_invoked_on_push_update() -> None:
    events: list[BadgeUpdate] = []
    cb: Callable[[BadgeUpdate], None] = events.append
    client = DaemonIpcClient(
        pipe_path=pipe_name_for_user("alice"),
        transport=FakeTransport(),
        on_badge_update=cb,
    )
    client.handle_badge_event(
        {"project_id": "p2", "stage_name": "spice", "state": "fresh", "stale": True}
    )
    assert len(events) == 1
    assert events[0].state == "stale"


def test_successful_current_stage_maps_to_green_fresh_badge() -> None:
    client = DaemonIpcClient(
        pipe_path=pipe_name_for_user("alice"),
        transport=FakeTransport(),
    )

    update = client.handle_badge_event(
        {
            "project_id": "p3",
            "stage_name": "lint",
            "state": "SUCCEEDED",
            "stale": False,
        }
    )

    assert update.state == "fresh"
    assert BADGE_COLORS[update.state] == "#22c55e"
