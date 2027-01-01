"""Length-prefixed JSON IPC wire protocol."""

from __future__ import annotations

import json
import struct
from collections.abc import Mapping

HEADER_FMT = "<I"
HEADER_SIZE = struct.calcsize(HEADER_FMT)
MAX_FRAME_BYTES = 16 * 1024 * 1024  # 16 MiB safety cap

SUPPORTED_COMMANDS: frozenset[str] = frozenset(
    {
        "show_ui",
        "run_stage",
        "cancel_stage",
        "get_status",
        "lease_port",
        "release_port",
        "ping",
        "shutdown",
    }
)


class ProtocolError(ValueError):
    """Raised when an IPC frame is malformed or violates the command schema."""


def encode_frame(message: Mapping[str, object]) -> bytes:
    """Encode a mapping as a 4-byte little-endian length-prefixed UTF-8 JSON frame."""
    payload = json.dumps(message, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    if len(payload) > MAX_FRAME_BYTES:
        raise ProtocolError(f"Frame exceeds max size ({len(payload)} > {MAX_FRAME_BYTES})")
    return struct.pack(HEADER_FMT, len(payload)) + payload


def parse_message(payload: bytes) -> dict[str, object]:
    """Parse and validate a raw UTF-8 JSON command payload."""
    try:
        decoded = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProtocolError(f"Malformed JSON payload: {exc}") from exc

    if not isinstance(decoded, dict):
        raise ProtocolError("IPC message must be a JSON object")

    command = decoded.get("command")
    if not isinstance(command, str) or command not in SUPPORTED_COMMANDS:
        raise ProtocolError(f"Unsupported IPC command: {command!r}")

    raw_payload = decoded.get("payload", {})
    if not isinstance(raw_payload, dict):
        raise ProtocolError("IPC 'payload' field must be a JSON object")

    return {"command": command, "payload": raw_payload}


def decode_frame(frame: bytes) -> dict[str, object]:
    """Decode a complete length-prefixed frame into a validated command dict."""
    if len(frame) < HEADER_SIZE:
        raise ProtocolError("Frame shorter than 4-byte length header")
    (length,) = struct.unpack(HEADER_FMT, frame[:HEADER_SIZE])
    if length > MAX_FRAME_BYTES:
        raise ProtocolError(f"Frame length {length} exceeds maximum {MAX_FRAME_BYTES}")
    body = frame[HEADER_SIZE:]
    if len(body) != length:
        raise ProtocolError(f"Frame body length mismatch (expected {length}, got {len(body)})")
    return parse_message(body)
