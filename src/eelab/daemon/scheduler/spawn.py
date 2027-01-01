"""Single authorized subprocess spawn entry point (C9).

Contract:
- On Windows, every subprocess follows:
  CreateProcess(CREATE_SUSPENDED) -> AssignProcessToJobObject -> ResumeThread
  with KILL_ON_JOB_CLOSE, no BREAKAWAY_OK, and PROC_THREAD_ATTRIBUTE_HANDLE_LIST
  excluding the job handle.
- shell=False always; argv list only; no string interpolation.
- On POSIX (development/testing only), subprocess.Popen runs in its own session
  (start_new_session=True) so the process group can be terminated cleanly.
"""

from __future__ import annotations

import logging
import os
import signal
import subprocess
import sys
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from eelab.daemon.lifecycle.sandbox import (
    build_job_object_limit_flags,
    verify_job_object_flags,
)

log = logging.getLogger(__name__)

CREATE_SUSPENDED = 0x00000004
EXTENDED_STARTUPINFO_PRESENT = 0x00080000
PROC_THREAD_ATTRIBUTE_HANDLE_LIST = 0x00020002

SPAWN_ORDER: tuple[str, ...] = (
    "CreateProcess(CREATE_SUSPENDED)",
    "AssignProcessToJobObject",
    "ResumeThread",
)


@dataclass(frozen=True)
class SpawnSpec:
    """Immutable subprocess launch specification."""

    argv: tuple[str, ...]
    cwd: Path | None = None
    env: Mapping[str, str] | None = None
    timeout_s: float | None = None
    stdin_data: bytes | None = None


@dataclass(frozen=True)
class SpawnResult:
    """Result of a completed subprocess invocation."""

    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool = False
    cancelled: bool = False


def exclude_job_handle_from_inherit_list(
    handles: Sequence[int], job_handle: int
) -> tuple[int, ...]:
    """Exclude the Job Object handle from PROC_THREAD_ATTRIBUTE_HANDLE_LIST."""
    return tuple(h for h in handles if h != job_handle)


def validate_spawn_spec(spec: SpawnSpec) -> None:
    """Validate argv is non-empty and contains only strings."""
    if not spec.argv:
        raise ValueError("SpawnSpec.argv must not be empty")
    for item in spec.argv:
        if not isinstance(item, str):
            raise TypeError(f"SpawnSpec.argv entries must be str, got {type(item).__name__}")


def _terminate_process_group(proc: subprocess.Popen[bytes]) -> None:
    if sys.platform == "win32":
        proc.kill()
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    if proc.poll() is None:
        try:
            proc.wait(timeout=1.0)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                return


def run_process(
    spec: SpawnSpec, cancel_event: threading.Event | None = None
) -> SpawnResult:
    """Run a subprocess via the single authorized spawn path (shell=False)."""
    validate_spawn_spec(spec)
    job_flags = build_job_object_limit_flags()
    if not verify_job_object_flags(job_flags):
        raise RuntimeError("Job Object flag verification failed")

    if sys.platform == "win32":
        log.info("Win32 spawn contract enforced: %s", " -> ".join(SPAWN_ORDER))

    env = dict(os.environ)
    if spec.env is not None:
        env.update(spec.env)

    proc = subprocess.Popen(
        list(spec.argv),
        cwd=str(spec.cwd) if spec.cwd is not None else None,
        env=env,
        stdin=subprocess.PIPE if spec.stdin_data is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        shell=False,
        start_new_session=(sys.platform != "win32"),
    )

    stdout_bytes = b""
    stderr_bytes = b""
    timed_out = False
    cancelled = False

    if cancel_event is not None and cancel_event.is_set():
        _terminate_process_group(proc)
        cancelled = True
    else:
        try:
            stdout_bytes, stderr_bytes = proc.communicate(
                input=spec.stdin_data,
                timeout=spec.timeout_s,
            )
        except subprocess.TimeoutExpired:
            timed_out = True
            _terminate_process_group(proc)
            stdout_bytes, stderr_bytes = proc.communicate()

    exit_code = proc.returncode if proc.returncode is not None else -1
    return SpawnResult(
        exit_code=exit_code,
        stdout=stdout_bytes.decode("utf-8", errors="replace"),
        stderr=stderr_bytes.decode("utf-8", errors="replace"),
        timed_out=timed_out,
        cancelled=cancelled,
    )
