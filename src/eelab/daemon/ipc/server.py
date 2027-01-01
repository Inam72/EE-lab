"""IPC server (Windows named pipe contract; AF_UNIX local socket on POSIX).

No TCP port is ever bound. Malformed JSON payloads are dropped, logged, and
recorded in audit_log without crashing the server loop.
"""

from __future__ import annotations

import logging
import os
import socket
import struct
import sys
import threading
from pathlib import Path

from eelab.daemon.ipc.dispatch import CommandDispatcher
from eelab.daemon.ipc.protocol import (
    HEADER_FMT,
    HEADER_SIZE,
    MAX_FRAME_BYTES,
    ProtocolError,
    encode_frame,
    parse_message,
)
from eelab.daemon.ipc.security import build_pipe_name
from eelab.daemon.state.db import DaemonDB

log = logging.getLogger(__name__)


def default_endpoint() -> str:
    """Return platform-appropriate non-TCP IPC endpoint path."""
    if sys.platform == "win32":
        return build_pipe_name()
    return str(Path.home() / ".local" / "run" / "eelab.sock")


def _recv_exact(conn: socket.socket, count: int) -> bytes | None:
    chunks: list[bytes] = []
    remaining = count
    while remaining > 0:
        data = conn.recv(remaining)
        if not data:
            return None
        chunks.append(data)
        remaining -= len(data)
    return b"".join(chunks)


class IPCServer:
    """Single-user local IPC server accepting length-prefixed JSON commands."""

    def __init__(self, endpoint: str, dispatcher: CommandDispatcher, db: DaemonDB) -> None:
        self._endpoint = endpoint
        self._dispatcher = dispatcher
        self._db = db
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._sock: socket.socket | None = None

    @property
    def endpoint(self) -> str:
        return self._endpoint

    def start(self) -> None:
        """Start serving requests in a background thread."""
        if sys.platform == "win32":
            raise NotImplementedError(
                "Windows CreateNamedPipeW runtime server must be executed on Windows hosts"
            )
        sock_path = Path(self._endpoint)
        sock_path.parent.mkdir(parents=True, exist_ok=True)
        if sock_path.exists():
            sock_path.unlink()
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.bind(str(sock_path))
        os.chmod(sock_path, 0o600)
        sock.listen(16)
        sock.settimeout(0.1)
        self._sock = sock
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._serve_loop, name="eelab-ipc", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop the IPC server and clean up the socket file."""
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        if self._sock is not None:
            self._sock.close()
            self._sock = None
        if sys.platform != "win32":
            sock_path = Path(self._endpoint)
            if sock_path.exists():
                sock_path.unlink()

    def _serve_loop(self) -> None:
        sock = self._sock
        if sock is None:
            return
        while not self._stop_event.is_set():
            try:
                conn, _ = sock.accept()
            except TimeoutError:
                continue
            except OSError as exc:
                if self._stop_event.is_set():
                    break
                log.warning("IPC accept error: %s", exc)
                continue
            self._handle_connection(conn)

    def _handle_connection(self, conn: socket.socket) -> None:
        with conn:
            conn.settimeout(5.0)
            header = _recv_exact(conn, HEADER_SIZE)
            if header is None:
                return
            (length,) = struct.unpack(HEADER_FMT, header)
            if length > MAX_FRAME_BYTES:
                log.warning("Dropping oversized IPC frame: %d bytes", length)
                self._db.append_audit("MALFORMED_MESSAGE", "ipc-client", {"length": length})
                conn.sendall(encode_frame({"ok": False, "error": "Frame too large"}))
                return
            body = _recv_exact(conn, length)
            if body is None:
                return
            try:
                msg = parse_message(body)
            except ProtocolError as exc:
                log.warning("Dropping malformed IPC message: %s", exc)
                self._db.append_audit("MALFORMED_MESSAGE", "ipc-client", {"error": str(exc)})
                conn.sendall(encode_frame({"ok": False, "error": str(exc)}))
                return
            command = str(msg["command"])
            payload = msg["payload"]
            if not isinstance(payload, dict):
                conn.sendall(encode_frame({"ok": False, "error": "Invalid payload"}))
                return
            response = self._dispatcher.dispatch(command, payload)
            conn.sendall(encode_frame(response))
