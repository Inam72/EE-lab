import struct
from pathlib import Path

import pytest

from eelab.daemon.ipc.client import IPCClient
from eelab.daemon.ipc.dispatch import CommandDispatcher
from eelab.daemon.ipc.protocol import (
    SUPPORTED_COMMANDS,
    ProtocolError,
    decode_frame,
    encode_frame,
    parse_message,
)
from eelab.daemon.ipc.server import IPCServer
from eelab.daemon.state.db import DaemonDB


def test_frame_roundtrip_and_malformed_json() -> None:
    raw = encode_frame({"command": "ping", "payload": {}})
    length = struct.unpack("<I", raw[:4])[0]
    assert length == len(raw) - 4
    msg = decode_frame(raw)
    assert msg["command"] == "ping"

    with pytest.raises(ProtocolError):
        parse_message(b"{not-valid-json")

    with pytest.raises(ProtocolError):
        parse_message(b'{"command": "drop_tables"}')


def test_supported_commands_complete() -> None:
    expected = {
        "show_ui",
        "run_stage",
        "cancel_stage",
        "get_status",
        "lease_port",
        "release_port",
        "ping",
        "shutdown",
    }
    assert expected == SUPPORTED_COMMANDS


def test_ipc_server_roundtrip_and_malformed_does_not_crash(tmp_path: Path) -> None:
    db = DaemonDB(tmp_path / "daemon.db")
    dispatcher = CommandDispatcher(db=db)
    endpoint = str(tmp_path / "eelab.sock")
    server = IPCServer(endpoint=endpoint, dispatcher=dispatcher, db=db)
    server.start()
    try:
        client = IPCClient(endpoint=endpoint)
        resp = client.send("ping")
        assert resp["ok"] is True
        result = resp["result"]
        assert isinstance(result, dict)
        assert result["pong"] is True

        # Send malformed JSON directly over the socket
        bad_resp = client.send_raw(b"{broken-json")
        assert bad_resp["ok"] is False

        # Server must still respond cleanly to subsequent valid requests
        resp2 = client.send("get_status")
        assert resp2["ok"] is True

        # Audit log recorded accepted commands and malformed message
        events = [row["event_type"] for row in db.get_audit_log()]
        assert "COMMAND_ACCEPTED" in events
        assert "MALFORMED_MESSAGE" in events
    finally:
        server.stop()
        db.close()
