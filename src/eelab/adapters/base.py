"""Shared adapter helpers for detection, lifecycle probes, and verification."""

from __future__ import annotations

import shutil
from collections.abc import Sequence
from pathlib import Path

from eelab.shared.adapters.protocols import FileLoadStatus, ToolInfo


def detect_executable(
    name: str, candidates: Sequence[str], default_version: str = "unknown"
) -> ToolInfo:
    """Locate an executable on PATH without hardcoding machine-specific paths."""
    for candidate in candidates:
        found = shutil.which(candidate)
        if found is not None:
            return ToolInfo(
                name=name, executable=Path(found), version=default_version, available=True
            )
    return ToolInfo(name=name, executable=None, version="missing", available=False)


def verify_file_loaded_by_marker(path: Path, open_handles: Sequence[Path]) -> FileLoadStatus:
    """Verify a file is open using resolved handle evidence, never title-bar or mtime alone."""
    if not path.exists():
        return FileLoadStatus.UNKNOWN
    resolved = path.resolve()
    for handle in open_handles:
        if handle.resolve() == resolved:
            return FileLoadStatus.VERIFIED
    return FileLoadStatus.INCONCLUSIVE
