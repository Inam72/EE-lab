"""Single authorized subprocess spawn entry point (C9)."""

from __future__ import annotations

import ctypes
import logging
import os
import signal
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from ctypes import wintypes

from eelab.adapters.base import ProcessResult, ProcessRunner
from eelab.daemon.lifecycle.sandbox import (
    build_job_object_limit_flags,
    verify_job_object_flags,
)

log = logging.getLogger(__name__)

CREATE_SUSPENDED = 0x00000004
EXTENDED_STARTUPINFO_PRESENT = 0x00080000
PROC_THREAD_ATTRIBUTE_HANDLE_LIST = 0x00020002
JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
WAIT_OBJECT_0 = 0x00000000
WAIT_TIMEOUT = 0x00000102
WAIT_FAILED = 0xFFFFFFFF

SPAWN_ORDER: tuple[str, ...] = (
    "CreateProcess(CREATE_SUSPENDED)",
    "AssignProcessToJobObject",
    "ResumeThread",
)

SpawnResult = ProcessResult


@dataclass(frozen=True, slots=True)
class SpawnSpec:
    """Immutable subprocess launch specification."""

    argv: tuple[str, ...]
    cwd: Path | None = None
    env: Mapping[str, str] | None = None
    timeout_s: float | None = None
    stdin_data: bytes | None = None
    stdin_pipe: bool = False


class _BasicLimitInformation(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_longlong),
        ("PerJobUserTimeLimit", ctypes.c_longlong),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class _IoCounters(ctypes.Structure):
    _fields_ = [
        ("ReadOperationCount", ctypes.c_ulonglong),
        ("WriteOperationCount", ctypes.c_ulonglong),
        ("OtherOperationCount", ctypes.c_ulonglong),
        ("ReadTransferCount", ctypes.c_ulonglong),
        ("WriteTransferCount", ctypes.c_ulonglong),
        ("OtherTransferCount", ctypes.c_ulonglong),
    ]


class _ExtendedLimitInformation(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _BasicLimitInformation),
        ("IoInfo", _IoCounters),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class _ThreadEntry(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ThreadID", wintypes.DWORD),
        ("th32OwnerProcessID", wintypes.DWORD),
        ("tpBasePri", wintypes.LONG),
        ("tpDeltaPri", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
    ]


@dataclass
class _ActiveJob:
    process: subprocess.Popen[bytes]
    job_handle: int | None
    cancelled: bool = False


_ACTIVE_JOBS: dict[str, _ActiveJob] = {}
_ACTIVE_JOBS_LOCK = threading.RLock()


class DaemonProcessRunner:
    """Injected adapter process runner backed by the daemon's Job Object registry."""

    def run(
        self,
        argv: Sequence[str],
        cwd: Path,
        timeout_s: float | None = None,
        cancel_event: threading.Event | None = None,
        run_id: str | int | None = None,
    ) -> ProcessResult:
        return run_process(
            SpawnSpec(
                argv=tuple(argv),
                cwd=cwd,
                timeout_s=timeout_s,
            ),
            cancel_event=cancel_event,
            run_id=run_id,
        )

    def cancel(self, run_id: str | int) -> None:
        if not cancel_process(run_id):
            log.info("No process job is active for run %s; it may have completed", run_id)


def exclude_job_handle_from_inherit_list(
    handles: Sequence[int], job_handle: int
) -> tuple[int, ...]:
    """Exclude the Job Object handle from PROC_THREAD_ATTRIBUTE_HANDLE_LIST."""
    return tuple(handle for handle in handles if handle != job_handle)


def validate_spawn_spec(spec: SpawnSpec) -> None:
    """Validate argv is non-empty and contains only strings."""
    if not spec.argv:
        raise ValueError("SpawnSpec.argv must not be empty")
    for item in spec.argv:
        if not isinstance(item, str):
            raise TypeError(f"SpawnSpec.argv entries must be str, got {type(item).__name__}")


def _kernel32() -> ctypes.WinDLL:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.SetInformationJobObject.argtypes = (
        wintypes.HANDLE,
        wintypes.INT,
        ctypes.c_void_p,
        wintypes.DWORD,
    )
    kernel32.SetInformationJobObject.restype = wintypes.BOOL
    kernel32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
    kernel32.ResumeThread.argtypes = (wintypes.HANDLE,)
    kernel32.ResumeThread.restype = wintypes.DWORD
    kernel32.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
    kernel32.TerminateJobObject.restype = wintypes.BOOL
    kernel32.TerminateProcess.argtypes = (wintypes.HANDLE, wintypes.UINT)
    kernel32.TerminateProcess.restype = wintypes.BOOL
    kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel32.CloseHandle.restype = wintypes.BOOL
    kernel32.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.Thread32First.argtypes = (wintypes.HANDLE, ctypes.POINTER(_ThreadEntry))
    kernel32.Thread32First.restype = wintypes.BOOL
    kernel32.Thread32Next.argtypes = (wintypes.HANDLE, ctypes.POINTER(_ThreadEntry))
    kernel32.Thread32Next.restype = wintypes.BOOL
    kernel32.OpenThread.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.OpenThread.restype = wintypes.HANDLE
    return kernel32


def _resume_suspended_process(kernel32: ctypes.WinDLL, process: subprocess.Popen[bytes]) -> None:
    snapshot = kernel32.CreateToolhelp32Snapshot(0x00000004, 0)
    if snapshot == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    entry = _ThreadEntry()
    entry.dwSize = ctypes.sizeof(entry)
    try:
        found_thread = kernel32.Thread32First(snapshot, ctypes.byref(entry))
        while found_thread:
            if entry.th32OwnerProcessID == process.pid:
                thread_handle = kernel32.OpenThread(0x0002, False, entry.th32ThreadID)
                if not thread_handle:
                    raise ctypes.WinError(ctypes.get_last_error())
                try:
                    if kernel32.ResumeThread(thread_handle) == WAIT_FAILED:
                        raise ctypes.WinError(ctypes.get_last_error())
                    return
                finally:
                    kernel32.CloseHandle(thread_handle)
            found_thread = kernel32.Thread32Next(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)
    raise RuntimeError(f"Could not find the suspended primary thread for process {process.pid}")


def _create_windows_job(kernel32: ctypes.WinDLL) -> int:
    job_handle = kernel32.CreateJobObjectW(None, None)
    if not job_handle:
        raise ctypes.WinError(ctypes.get_last_error())
    info = _ExtendedLimitInformation()
    info.BasicLimitInformation.LimitFlags = build_job_object_limit_flags()
    if not kernel32.SetInformationJobObject(
        job_handle,
        JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
        ctypes.byref(info),
        ctypes.sizeof(info),
    ):
        error = ctypes.WinError(ctypes.get_last_error())
        kernel32.CloseHandle(job_handle)
        raise error
    return int(job_handle)


def _create_windows_process(
    spec: SpawnSpec,
    env: Mapping[str, str],
    kernel32: ctypes.WinDLL,
) -> tuple[subprocess.Popen[bytes], int]:
    job_handle = _create_windows_job(kernel32)
    process: subprocess.Popen[bytes] | None = None
    try:
        process = subprocess.Popen(
            list(spec.argv),
            cwd=str(spec.cwd) if spec.cwd is not None else None,
            env=dict(env),
            stdin=(
                subprocess.PIPE
                if spec.stdin_data is not None or spec.stdin_pipe
                else subprocess.DEVNULL
            ),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            shell=False,
            close_fds=True,
            creationflags=CREATE_SUSPENDED,
        )
        if not kernel32.AssignProcessToJobObject(job_handle, process._handle):
            raise ctypes.WinError(ctypes.get_last_error())
        _resume_suspended_process(kernel32, process)
        return process, job_handle
    except BaseException:
        if process is not None:
            process.kill()
            process.wait()
        kernel32.CloseHandle(job_handle)
        raise


def _terminate_windows_job(active: _ActiveJob) -> None:
    if active.job_handle is None:
        raise RuntimeError("Windows process is missing its Job Object handle")
    kernel32 = _kernel32()
    process_handle = active.process._handle
    if not kernel32.TerminateJobObject(active.job_handle, 1):
        if active.process.poll() is None:
            raise ctypes.WinError(ctypes.get_last_error())
    wait_result = kernel32.WaitForSingleObject(process_handle, 5000)
    if wait_result == WAIT_TIMEOUT:
        if not kernel32.TerminateProcess(process_handle, 1) and active.process.poll() is None:
            raise ctypes.WinError(ctypes.get_last_error())
        wait_result = kernel32.WaitForSingleObject(process_handle, 5000)
    if wait_result == WAIT_TIMEOUT:
        raise TimeoutError("Timed out waiting for the Job Object process to terminate")
    if wait_result == WAIT_FAILED:
        raise ctypes.WinError(ctypes.get_last_error())
    if wait_result != WAIT_OBJECT_0:
        raise RuntimeError(f"Unexpected process wait result: {wait_result}")


def _terminate_process_group(process: subprocess.Popen[bytes]) -> None:
    if sys.platform == "win32":
        process.kill()
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    if process.poll() is None:
        try:
            process.wait(timeout=1.0)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                return


def _spawn_active_process(spec: SpawnSpec, run_id: str) -> _ActiveJob:
    validate_spawn_spec(spec)
    job_flags = build_job_object_limit_flags()
    if not verify_job_object_flags(job_flags):
        raise RuntimeError("Job Object flag verification failed")

    env = dict(os.environ)
    if spec.env is not None:
        env.update(spec.env)
    if sys.platform == "win32":
        log.info("Win32 spawn contract enforced: %s", " -> ".join(SPAWN_ORDER))
        process, job_handle = _create_windows_process(spec, env, _kernel32())
    else:
        process = subprocess.Popen(
            list(spec.argv),
            cwd=str(spec.cwd) if spec.cwd is not None else None,
            env=env,
            stdin=(
                subprocess.PIPE
                if spec.stdin_data is not None or spec.stdin_pipe
                else subprocess.DEVNULL
            ),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            shell=False,
            start_new_session=True,
        )
        job_handle = None

    active = _ActiveJob(process=process, job_handle=job_handle)
    with _ACTIVE_JOBS_LOCK:
        collision = run_id in _ACTIVE_JOBS
        if not collision:
            _ACTIVE_JOBS[run_id] = active
    if collision:
        if sys.platform == "win32":
            _terminate_windows_job(active)
            if job_handle is not None and not _kernel32().CloseHandle(job_handle):
                raise ctypes.WinError(ctypes.get_last_error())
        else:
            _terminate_process_group(process)
        raise RuntimeError(f"A process is already registered for run {run_id!r}")
    return active


def _finish_active_process(run_id: str, active: _ActiveJob) -> None:
    if active.process.poll() is None:
        raise RuntimeError(f"Process for run {run_id!r} is still active")
    with _ACTIVE_JOBS_LOCK:
        if _ACTIVE_JOBS.get(run_id) is not active:
            raise RuntimeError(f"Process registration for run {run_id!r} was lost")
        del _ACTIVE_JOBS[run_id]
    if active.job_handle is not None and not _kernel32().CloseHandle(active.job_handle):
        raise ctypes.WinError(ctypes.get_last_error())


def start_persistent_process(spec: SpawnSpec, run_id: str) -> subprocess.Popen[bytes]:
    """Start and register a long-lived process through the standard spawn contract."""
    with _ACTIVE_JOBS_LOCK:
        if run_id in _ACTIVE_JOBS:
            raise RuntimeError(f"A process is already registered for run {run_id!r}")
    active = _spawn_active_process(spec, run_id)
    return active.process


def stop_persistent_process(run_id: str, graceful_timeout_s: float = 1.0) -> None:
    """Wait for a persistent process, then terminate its job and release its handle."""
    with _ACTIVE_JOBS_LOCK:
        active = _ACTIVE_JOBS.get(run_id)
    if active is None:
        raise RuntimeError(f"No process is registered for run {run_id!r}")
    try:
        active.process.wait(timeout=graceful_timeout_s)
    except subprocess.TimeoutExpired:
        if not cancel_process(run_id):
            raise RuntimeError(f"Process registration for run {run_id!r} disappeared")
        active.process.wait(timeout=5.0)
    _finish_active_process(run_id, active)


def cancel_process(run_id: str | int) -> bool:
    """Terminate the registered process job for a run and wait for its root process."""
    key = str(run_id)
    with _ACTIVE_JOBS_LOCK:
        active = _ACTIVE_JOBS.get(key)
        if active is None:
            return False
        active.cancelled = True

    if sys.platform == "win32":
        _terminate_windows_job(active)
    else:
        _terminate_process_group(active.process)
    return True


def run_process(
    spec: SpawnSpec,
    cancel_event: threading.Event | None = None,
    run_id: str | int | None = None,
) -> SpawnResult:
    """Run an argv-only child in a run-scoped process group or Windows Job Object."""
    key = str(run_id) if run_id is not None else uuid.uuid4().hex
    if cancel_event is not None and cancel_event.is_set():
        return SpawnResult(exit_code=-1, stdout="", stderr="", cancelled=True)
    active = _spawn_active_process(spec, key)
    process = active.process

    timed_out = False
    remaining_input = spec.stdin_data
    started_at = time.monotonic()
    try:
        while True:
            if cancel_event is not None and cancel_event.is_set():
                cancel_process(key)
            try:
                stdout_bytes, stderr_bytes = process.communicate(
                    input=remaining_input,
                    timeout=0.05,
                )
                break
            except subprocess.TimeoutExpired:
                remaining_input = None
                if (
                    spec.timeout_s is not None
                    and time.monotonic() - started_at >= spec.timeout_s
                ):
                    timed_out = True
                    cancel_process(key)
        exit_code = process.returncode if process.returncode is not None else -1
        return SpawnResult(
            exit_code=exit_code,
            stdout=stdout_bytes.decode("utf-8", errors="replace"),
            stderr=stderr_bytes.decode("utf-8", errors="replace"),
            timed_out=timed_out,
            cancelled=active.cancelled,
        )
    finally:
        if process.poll() is None:
            cancel_process(key)
        _finish_active_process(key, active)
