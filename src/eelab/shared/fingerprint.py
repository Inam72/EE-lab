"""Content, execution identity, and output fingerprinting (PROTECTED).

Core invariant: content hash -> execution identity -> output hash.
All hashes are lowercase SHA-256 hex digests over canonical representations.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from pathlib import Path

_CHUNK_SIZE = 65536


def hash_bytes(data: bytes) -> str:
    """Return SHA-256 hex digest of raw bytes."""
    return hashlib.sha256(data).hexdigest()


def hash_file(path: Path) -> str:
    """Return SHA-256 hex digest of a file's contents."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(_CHUNK_SIZE)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def compute_content_fingerprint(paths: Sequence[Path]) -> str:
    """Compute a deterministic, order-independent content hash for input files.

    Each entry binds normalized filename (basename if relative sorting is needed)
    and file content digest so renaming or modifying any file changes the hash.
    """
    entries: list[tuple[str, str]] = []
    for path in paths:
        entries.append((path.name, hash_file(path)))
    entries.sort(key=lambda item: (item[0], item[1]))
    payload = json.dumps(entries, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hash_bytes(payload)


def compute_execution_identity(
    stage_name: str,
    tool_version: str,
    content_fingerprint: str,
    params: Mapping[str, object] | None = None,
) -> str:
    """Compute execution identity binding stage, tool version, inputs, and params."""
    canonical = {
        "stage": stage_name,
        "tool_version": tool_version,
        "content_fingerprint": content_fingerprint,
        "params": dict(sorted((params or {}).items())),
    }
    payload = json.dumps(
        canonical,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    return hash_bytes(payload)


def compute_output_fingerprint(output_paths: Sequence[Path]) -> str:
    """Compute a deterministic SHA-256 fingerprint over stage output files."""
    return compute_content_fingerprint(output_paths)


def is_deterministic(first_output_fp: str, second_output_fp: str) -> bool:
    """Return True when two runs of the same execution identity produce identical outputs."""
    return first_output_fp == second_output_fp
