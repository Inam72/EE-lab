"""Daemon-independent tool launch path.

Fast path must work even when the daemon is dead. Uses Bit 4's AdapterLifecycle
protocol when provided, or falls back to direct subprocess.Popen(shell=False).
"""

from __future__ import annotations

import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

from eelab.launcher.contracts import AdapterLifecycle, LaunchMode

logger = logging.getLogger(__name__)

LaunchAction = Literal["focused", "launched_adapter", "launched_direct"]


class SpawnFn(Protocol):
    """Protocol for injectable process spawners matching shell=False contract."""

    def __call__(self, argv: list[str], *, shell: bool) -> int:
        ...


@dataclass(frozen=True, slots=True)
class LaunchResult:
    tool_id: str
    action: LaunchAction
    pid: int | None = None
    file_path: Path | None = None


def _default_popen_spawn(argv: list[str], *, shell: bool) -> int:
    if shell:
        raise ValueError("shell=True is forbidden by EE Lab rule C9")
    proc = subprocess.Popen(argv, shell=False)
    return int(proc.pid)


class ToolLauncher:
    """Launches or focuses EE tools without requiring a running daemon."""

    def __init__(
        self,
        spawn_fn: SpawnFn | None = None,
    ) -> None:
        self._spawn_fn: SpawnFn = spawn_fn or _default_popen_spawn

    def launch_tool(
        self,
        tool_id: str,
        executable: str,
        file_path: Path | None = None,
        mode: LaunchMode = "resume",
        adapter: AdapterLifecycle | None = None,
        extra_args: tuple[str, ...] = (),
    ) -> LaunchResult:
        target_file = None if mode == "blank" else file_path

        if adapter is not None:
            if adapter.is_running() and mode != "blank":
                hwnd = adapter.find_window()
                if hwnd is not None and adapter.focus():
                    logger.info("Focused running tool %s (hwnd=%s)", tool_id, hwnd)
                    return LaunchResult(tool_id=tool_id, action="focused", file_path=target_file)
            pid = adapter.launch(target_file, mode)
            logger.info("Launched tool %s via adapter (pid=%s, mode=%s)", tool_id, pid, mode)
            return LaunchResult(
                tool_id=tool_id,
                action="launched_adapter",
                pid=pid,
                file_path=target_file,
            )

        argv: list[str] = [executable, *extra_args]
        if target_file is not None:
            argv.append(str(target_file))
        pid = self._spawn_fn(argv, shell=False)
        logger.info("Launched tool %s directly (pid=%s, mode=%s)", tool_id, pid, mode)
        return LaunchResult(
            tool_id=tool_id,
            action="launched_direct",
            pid=pid,
            file_path=target_file,
        )
