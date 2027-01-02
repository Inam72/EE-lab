"""Persistent stdio Python worker with run-scoped child-process cancellation."""

from __future__ import annotations

import json
import logging
import math
import os
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Mapping
from pathlib import Path
from queue import Empty, Queue

from eelab.daemon.scheduler.spawn import (
    SpawnSpec,
    run_process,
    start_persistent_process,
    stop_persistent_process,
)
from eelab.shared.adapters.protocols import StageRequest, StageResult

log = logging.getLogger(__name__)

DEFAULT_IDLE_TIMEOUT_S = 1800.0
PRELOAD_MODULES: tuple[str, ...] = ("numpy", "scipy", "pint", "sympy", "spicelib")
_POLL_INTERVAL_S = 0.05

_WorkerResponse = dict[str, object] | Exception | None


def _decode_message(line: str) -> dict[str, object]:
    value: object = json.loads(line)
    if not isinstance(value, dict):
        raise ValueError("Worker protocol message must be a JSON object")
    message: dict[str, object] = {}
    for key, item in value.items():
        if not isinstance(key, str):
            raise ValueError("Worker protocol keys must be strings")
        message[key] = item
    return message


def _string_list(message: Mapping[str, object], key: str) -> tuple[str, ...]:
    value = message.get(key)
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"Worker protocol field {key!r} must be a list of strings")
    items: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise ValueError(f"Worker protocol field {key!r} must be a list of strings")
        items.append(item)
    return tuple(items)


def _float_value(message: Mapping[str, object], key: str) -> float | None:
    value = message.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Worker protocol field {key!r} must be numeric")
    result = float(value)
    if not math.isfinite(result) or result <= 0:
        raise ValueError(f"Worker protocol field {key!r} must be finite and positive")
    return result


def _execute_child(
    message: Mapping[str, object],
    cancel_event: threading.Event,
    completed: Queue[dict[str, object]],
) -> None:
    run_id = str(message["run_id"])
    try:
        argv = _string_list(message, "argv")
        if not argv:
            raise ValueError("Python stage argv must not be empty")
        cwd_raw = message.get("cwd")
        if not isinstance(cwd_raw, str):
            raise ValueError("Python stage cwd must be a string")
        result = run_process(
            SpawnSpec(
                argv=argv,
                cwd=Path(cwd_raw),
                timeout_s=_float_value(message, "timeout_s"),
            ),
            cancel_event=cancel_event,
            run_id=run_id,
        )
        response: dict[str, object] = {
            "cmd": "result",
            "run_id": run_id,
            "exit_code": result.exit_code,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "cancelled": result.cancelled,
            "timed_out": result.timed_out,
        }
    except (OSError, TimeoutError, ValueError) as exc:
        response = {
            "cmd": "result",
            "run_id": run_id,
            "exit_code": 1,
            "stdout": "",
            "stderr": f"{type(exc).__name__}: {exc}",
            "cancelled": False,
            "timed_out": False,
        }
    completed.put(response)


def _worker_write(message: Mapping[str, object]) -> None:
    sys.stdout.write(json.dumps(dict(message), separators=(",", ":")) + "\n")
    sys.stdout.flush()


def _worker_read_stdin(incoming: Queue[str | None]) -> None:
    for line in sys.stdin:
        incoming.put(line)
    incoming.put(None)


def _run_worker(idle_timeout_s: float) -> int:
    incoming: Queue[str | None] = Queue()
    threading.Thread(target=_worker_read_stdin, args=(incoming,), daemon=True).start()
    last_activity = time.monotonic()
    active_run_id: str | None = None
    active_cancel: threading.Event | None = None
    completed: Queue[dict[str, object]] = Queue()
    stage_thread: threading.Thread | None = None
    shutting_down = False

    while True:
        try:
            line = incoming.get(timeout=_POLL_INTERVAL_S)
            last_activity = time.monotonic()
            if line is None:
                shutting_down = True
            else:
                try:
                    message = _decode_message(line)
                    command = message.get("cmd")
                    if command == "ping":
                        _worker_write({"cmd": "pong"})
                    elif command == "run":
                        if active_run_id is not None:
                            _worker_write(
                                {
                                    "cmd": "error",
                                    "run_id": str(message.get("run_id", "")),
                                    "error": "A Python stage is already running",
                                }
                            )
                        else:
                            run_id = message.get("run_id")
                            if not isinstance(run_id, str) or not run_id:
                                raise ValueError("Worker run_id must be a non-empty string")
                            active_run_id = run_id
                            active_cancel = threading.Event()
                            stage_thread = threading.Thread(
                                target=_execute_child,
                                args=(message, active_cancel, completed),
                                daemon=True,
                            )
                            stage_thread.start()
                    elif command == "cancel":
                        run_id = message.get("run_id")
                        if (
                            isinstance(run_id, str)
                            and run_id == active_run_id
                            and active_cancel is not None
                        ):
                            active_cancel.set()
                            from eelab.daemon.scheduler.spawn import cancel_process

                            cancel_process(run_id)
                    elif command == "shutdown":
                        shutting_down = True
                        if active_run_id is not None and active_cancel is not None:
                            active_cancel.set()
                            from eelab.daemon.scheduler.spawn import cancel_process

                            cancel_process(active_run_id)
                    else:
                        _worker_write(
                            {"cmd": "error", "error": f"Unknown worker command: {command!r}"}
                        )
                except ValueError as exc:
                    _worker_write({"cmd": "error", "error": str(exc)})
        except Empty:
            pass

        try:
            response = completed.get_nowait()
        except Empty:
            response = None
        if response is not None:
            _worker_write(response)
            active_run_id = None
            active_cancel = None
            stage_thread = None
            last_activity = time.monotonic()

        if shutting_down and active_run_id is None:
            return 0
        if active_run_id is None and time.monotonic() - last_activity >= idle_timeout_s:
            return 0
        if stage_thread is not None and not stage_thread.is_alive() and active_run_id is not None:
            _worker_write(
                {
                    "cmd": "error",
                    "run_id": active_run_id,
                    "error": "Python stage worker exited without a result",
                }
            )
            active_run_id = None
            active_cancel = None
            stage_thread = None


class PythonWarmWorker:
    """Persistent Python stage executor communicating with the daemon over stdio."""

    def __init__(self, idle_timeout_s: float = DEFAULT_IDLE_TIMEOUT_S) -> None:
        if idle_timeout_s <= 0 or not math.isfinite(idle_timeout_s):
            raise ValueError("idle_timeout_s must be finite and positive")
        self._idle_timeout_s = idle_timeout_s
        self._lock = threading.RLock()
        self._process: subprocess.Popen[bytes] | None = None
        self._worker_id: str | None = None
        self._responses: Queue[_WorkerResponse] = Queue()
        self._active_run_id: int | None = None
        self._cancel_event: threading.Event | None = None
        self._cancel_sent = False

    @property
    def idle_timeout_s(self) -> float:
        return self._idle_timeout_s

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._process is not None and self._process.poll() is None

    def _read_responses(
        self, process: subprocess.Popen[bytes], responses: Queue[_WorkerResponse]
    ) -> None:
        if process.stdout is None:
            responses.put(RuntimeError("Warm worker stdout pipe is unavailable"))
            return
        try:
            for raw_line in process.stdout:
                try:
                    responses.put(_decode_message(raw_line.decode("utf-8")))
                except (UnicodeDecodeError, ValueError) as exc:
                    responses.put(exc)
                    return
        except OSError as exc:
            responses.put(exc)
            return
        responses.put(None)

    def _ensure_started(self) -> None:
        with self._lock:
            if self._process is not None and self._process.poll() is None:
                return
            if self._process is not None and self._worker_id is not None:
                old_process = self._process
                stop_persistent_process(self._worker_id)
                if old_process.stdin is not None:
                    old_process.stdin.close()
                if old_process.stdout is not None:
                    old_process.stdout.close()
                if old_process.stderr is not None:
                    old_process.stderr.close()

            self._worker_id = f"python-warm-worker-{uuid.uuid4().hex}"
            package_root = Path(__file__).resolve().parents[3]
            existing_pythonpath = os.environ.get("PYTHONPATH", "")
            pythonpath = str(package_root)
            if existing_pythonpath:
                pythonpath = os.pathsep.join((pythonpath, existing_pythonpath))
            self._process = start_persistent_process(
                SpawnSpec(
                    argv=(
                        sys.executable,
                        "-u",
                        "-m",
                        "eelab.daemon.workers.python_worker",
                        "--idle-timeout",
                        str(self._idle_timeout_s),
                    ),
                    cwd=package_root.parent,
                    env={"PYTHONPATH": pythonpath},
                    stdin_pipe=True,
                ),
                self._worker_id,
            )
            self._responses = Queue()
            threading.Thread(
                target=self._read_responses,
                args=(self._process, self._responses),
                daemon=True,
            ).start()

    def _write_locked(self, message: Mapping[str, object]) -> None:
        if self._process is None or self._process.stdin is None:
            raise RuntimeError("Warm worker stdin pipe is unavailable")
        self._process.stdin.write(
            (json.dumps(dict(message), separators=(",", ":")) + "\n").encode("utf-8")
        )
        self._process.stdin.flush()

    def _read_response(self, run_id: int) -> dict[str, object]:
        while True:
            try:
                response = self._responses.get(timeout=_POLL_INTERVAL_S)
            except Empty:
                if not self.is_running:
                    raise RuntimeError("Warm worker exited before returning a stage result")
                with self._lock:
                    should_cancel = (
                        self._active_run_id == run_id
                        and not self._cancel_sent
                        and self._active_cancelled()
                    )
                if should_cancel:
                    self.cancel_run(run_id)
                continue
            if isinstance(response, Exception):
                raise RuntimeError("Warm worker protocol failed") from response
            if response is None:
                raise RuntimeError("Warm worker closed its response pipe")
            if response.get("cmd") == "error":
                raise RuntimeError(str(response.get("error", "Warm worker stage failed")))
            response_run_id = response.get("run_id")
            if response_run_id is None or str(response_run_id) != str(run_id):
                raise RuntimeError("Warm worker returned a response for another run")
            return response

    def _active_cancelled(self) -> bool:
        return self._cancel_event is not None and self._cancel_event.is_set()

    def run_stage(self, request: StageRequest) -> StageResult:
        return self.run_stage_cancellable(request, threading.Event(), -1)

    def run_stage_cancellable(
        self,
        request: StageRequest,
        cancel_event: threading.Event,
        run_id: int,
    ) -> StageResult:
        argv = _string_list(request.params, "argv")
        if not argv:
            raise ValueError("Python stage argv must not be empty")
        output_names = _string_list(request.params, "outputs")
        outputs = tuple(
            (request.staging_dir / name).resolve()
            for name in output_names
        )
        root = request.staging_dir.resolve()
        if any(not output.is_relative_to(root) for output in outputs):
            raise ValueError("Python stage outputs must remain inside its staging directory")
        timeout_s = _float_value(request.params, "timeout_s")
        if cancel_event.is_set():
            return StageResult(exit_code=-1, outputs=(), stderr="Stage cancelled before execution")
        self._ensure_started()
        with self._lock:
            if self._active_run_id is not None:
                raise RuntimeError("A Python stage is already active in the warm worker")
            if cancel_event.is_set():
                return StageResult(
                    exit_code=-1,
                    outputs=(),
                    stderr="Stage cancelled before execution",
                )
            self._active_run_id = run_id
            self._cancel_event = cancel_event
            self._cancel_sent = False
            self._write_locked(
                {
                    "cmd": "run",
                    "run_id": str(run_id),
                    "argv": list(argv),
                    "cwd": str(request.staging_dir),
                    "outputs": list(output_names),
                    "timeout_s": timeout_s,
                }
            )
        try:
            response = self._read_response(run_id)
            exit_code = response.get("exit_code")
            stdout = response.get("stdout")
            stderr = response.get("stderr")
            if not isinstance(exit_code, int):
                raise RuntimeError("Warm worker returned an invalid exit code")
            if not isinstance(stdout, str) or not isinstance(stderr, str):
                raise RuntimeError("Warm worker returned invalid output streams")
            return StageResult(
                exit_code=exit_code,
                outputs=outputs,
                stdout=stdout,
                stderr=stderr,
                tool_version=self.get_tool_identity(),
            )
        finally:
            with self._lock:
                self._active_run_id = None
                self._cancel_event = None
                self._cancel_sent = False

    def cancel_run(self, run_id: int) -> None:
        with self._lock:
            if self._active_run_id != run_id:
                return
            if self._cancel_event is not None:
                self._cancel_event.set()
            if not self._cancel_sent:
                self._write_locked({"cmd": "cancel", "run_id": str(run_id)})
                self._cancel_sent = True

    def cancel(self) -> None:
        with self._lock:
            run_id = self._active_run_id
        if run_id is not None:
            self.cancel_run(run_id)

    def close(self) -> None:
        with self._lock:
            process = self._process
            worker_id = self._worker_id
            if process is None or worker_id is None:
                return
            if process.poll() is None:
                self._write_locked({"cmd": "shutdown"})
                if process.stdin is not None:
                    process.stdin.close()
        stop_persistent_process(worker_id)
        with self._lock:
            if process.stdout is not None:
                process.stdout.close()
            if process.stderr is not None:
                process.stderr.close()
            self._process = None
            self._worker_id = None
            self._active_run_id = None
            self._cancel_event = None

    def get_dynamic_deps(self, request: StageRequest) -> tuple[Path, ...]:
        return ()

    def get_tool_identity(self) -> str:
        return f"python-warm-worker:{sys.version_info.major}.{sys.version_info.minor}"

    def get_config_files(self) -> tuple[Path, ...]:
        return ()

    def get_model_lib_dirs(self) -> tuple[Path, ...]:
        return ()


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--idle-timeout", type=float, default=DEFAULT_IDLE_TIMEOUT_S)
    args = parser.parse_args(argv)
    if args.idle_timeout <= 0 or not math.isfinite(args.idle_timeout):
        raise ValueError("idle timeout must be finite and positive")
    return _run_worker(args.idle_timeout)


if __name__ == "__main__":
    raise SystemExit(main())
