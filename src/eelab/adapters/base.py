"""Shared adapter helpers for detection, lifecycle probes, and verification."""

from __future__ import annotations

import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from typing import Protocol

from eelab.shared.adapters.protocols import FileLoadStatus, ToolInfo


@dataclass(frozen=True, slots=True)
class ProcessResult:
    """Captured outcome from a process launched by the daemon scheduler."""

    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool = False
    cancelled: bool = False


class ProcessRunner(Protocol):
    """Injected process runner; adapter code never creates subprocesses directly."""

    def run(
        self,
        argv: Sequence[str],
        cwd: Path,
        timeout_s: float | None = None,
        cancel_event: Event | None = None,
        run_id: str | int | None = None,
    ) -> ProcessResult: ...

    def cancel(self, run_id: str | int) -> None: ...


def atomic_write_text(path: Path, content: str) -> None:
    """Write text through a sibling temporary file before replacing the target."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)


def atomic_copy_file(source: Path, target: Path) -> None:
    """Copy a file through a sibling temporary path before replacing the target."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    shutil.copyfile(source, tmp)
    tmp.replace(target)


def detect_executable(
    name: str,
    candidates: Sequence[str],
    default_version: str = "unknown",
    preferred_paths: Sequence[Path] = (),
) -> ToolInfo:
    """Check user-relative preferred locations before searching PATH."""
    for path in preferred_paths:
        if path.is_file():
            return ToolInfo(name=name, executable=path, version=default_version, available=True)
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
