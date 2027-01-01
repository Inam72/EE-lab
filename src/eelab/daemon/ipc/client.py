"""IPC client matching IPCServer framing."""

from __future__ import annotations

import json
import socket
import struct
import sys
from collections.abc import Mapping

from eelab.daemon.ipc.protocol import HEADER_FMT, HEADER_SIZE, ProtocolError, encode_frame


def _recv_exact(conn: socket.socket, count: int) -> bytes:
    chunks: list[bytes] = []
    remaining = count
    while remaining > 0:
        data = conn.recv(remaining)
        if not data:
            raise ProtocolError("Connection closed prematurely while reading IPC response")
        chunks.append(data)
        remaining -= len(data)
    return b"".join(chunks)


class IPCClient:
    """Sends length-prefixed JSON commands to the local eelabd IPC server."""

    def __init__(self, endpoint: str, timeout_s: float = 5.0) -> None:
        self._endpoint = endpoint
        self._timeout_s = timeout_s

    def send(self, command: str, payload: Mapping[str, object] | None = None) -> dict[str, object]:
        frame = encode_frame({"command": command, "payload": dict(payload or {})})
        return self._exchange(frame)

    def send_raw(self, raw_payload: bytes) -> dict[str, object]:
        frame = struct.pack(HEADER_FMT, len(raw_payload)) + raw_payload
        return self._exchange(frame)

    def _exchange(self, frame: bytes) -> dict[str, object]:
        if sys.platform == "win32":
            raise NotImplementedError(
                "Windows named-pipe client must be executed on Windows hosts"
            )
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
            conn.settimeout(self._timeout_s)
            conn.connect(self._endpoint)
            conn.sendall(frame)
            header = _recv_exact(conn, HEADER_SIZE)
            (length,) = struct.unpack(HEADER_FMT, header)
            body = _recv_exact(conn, length)
            decoded = json.loads(body.decode("utf-8"))
            if not isinstance(decoded, dict):
                raise ProtocolError("IPC response must be a JSON object")
            return decoded
