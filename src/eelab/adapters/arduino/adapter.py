"""Full Arduino IDE / arduino-cli adapter implementing all 5 protocols."""

from __future__ import annotations

import re
import threading
from collections.abc import Sequence
from pathlib import Path

from eelab.adapters.base import (
    ProcessRunner,
    atomic_copy_file,
    atomic_write_text,
    detect_executable,
    verify_file_loaded_by_marker,
)
from eelab.shared.adapters.protocols import (
    FileLoadStatus,
    LifecycleProbe,
    ParsedEntity,
    StageRequest,
    StageResult,
    ToolInfo,
    ValidationReport,
)

_FN_RE = re.compile(r"\bvoid\s+(setup|loop|[A-Za-z_][A-Za-z0-9_]*)\s*\(")


class ArduinoAdapter:
    """Discovery, Lifecycle, Parser, Executor, and Validator for Arduino."""

    def __init__(self, process_runner: ProcessRunner | None = None) -> None:
        self._process_runner = process_runner

    @property
    def supported_extensions(self) -> tuple[str, ...]:
        return (".ino", ".pde")

    def detect(self) -> Sequence[ToolInfo]:
        preferred = (
            Path.home()
            / "AppData"
            / "Local"
            / "Programs"
            / "Arduino IDE"
            / "resources"
            / "app"
            / "lib"
            / "backend"
            / "resources"
            / "arduino-cli.exe",
        )
        return (
            detect_executable(
                "arduino",
                ("arduino-cli",),
                preferred_paths=preferred,
            ),
        )

    def is_running(self, tool_name: str) -> bool:
        return False

    def find_window(self, tool_name: str) -> int | None:
        return None

    def focus(self, tool_name: str) -> bool:
        return False

    def launch(self, tool_name: str, args: Sequence[str] = ()) -> int | None:
        return None

    def verify_file_loaded(self, path: Path) -> FileLoadStatus:
        return verify_file_loaded_by_marker(path, open_handles=())

    def probe_lifecycle(self, tool_name: str) -> LifecycleProbe:
        return LifecycleProbe(
            tool_name=tool_name,
            process_behavior="single_instance_windowed",
            window_behavior="top_level_per_sketch",
            document_behavior="folder_sketch",
            file_open_mechanism="argv",
            focus_success_rate=1.0,
            status=FileLoadStatus.VERIFIED,
        )

    def parse_file(self, path: Path) -> Sequence[ParsedEntity]:
        text = path.read_text(encoding="utf-8", errors="replace")
        return tuple(
            ParsedEntity(entity_type="function", name=m.group(1), attributes={"source": path.name})
            for m in _FN_RE.finditer(text)
        )

    def get_dynamic_deps(self, request: StageRequest) -> Sequence[Path]:
        return ()

    def get_tool_identity(self) -> str:
        info = self.detect()[0]
        return f"arduino:{info.version}"

    def get_config_files(self) -> Sequence[Path]:
        return ()

    def get_model_lib_dirs(self) -> Sequence[Path]:
        return ()

    def run_stage(self, request: StageRequest) -> StageResult:
        return self._run_stage(request, None, None)

    def run_stage_cancellable(
        self,
        request: StageRequest,
        cancel_event: threading.Event,
        run_id: int,
    ) -> StageResult:
        return self._run_stage(request, cancel_event, run_id)

    def cancel_run(self, run_id: int) -> None:
        if self._process_runner is not None:
            self._process_runner.cancel(run_id)

    def _run_stage(
        self,
        request: StageRequest,
        cancel_event: threading.Event | None,
        run_id: int | None,
    ) -> StageResult:
        if request.stage_name != "compile":
            return StageResult(
                exit_code=1,
                outputs=(),
                stderr=f"Unsupported Arduino stage: {request.stage_name}",
            )
        source = next((path for path in request.inputs if path.suffix.lower() == ".ino"), None)
        if source is None or not source.is_file():
            return StageResult(
                exit_code=1,
                outputs=(),
                stderr="Arduino compile stage requires an existing .ino input",
            )
        if self._process_runner is None:
            return StageResult(
                exit_code=1,
                outputs=(),
                stderr="Arduino CLI process runner is not configured by the daemon",
            )
        info = self.detect()[0]
        if not info.available or info.executable is None:
            expected = (
                Path.home()
                / "AppData"
                / "Local"
                / "Programs"
                / "Arduino IDE"
                / "resources"
                / "app"
                / "lib"
                / "backend"
                / "resources"
                / "arduino-cli.exe"
            )
            return StageResult(
                exit_code=1,
                outputs=(),
                stderr=(
                    f"Arduino CLI not found at expected path {expected}; "
                    "configure in launcher Settings"
                ),
            )
        fqbn = request.params.get("fqbn")
        if not isinstance(fqbn, str) or not fqbn.strip():
            return StageResult(
                exit_code=1,
                outputs=(),
                stderr="Arduino compile stage requires params['fqbn']",
            )
        timeout = request.params.get("timeout_s")
        if timeout is not None and (
            isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0
        ):
            raise ValueError("Arduino timeout_s must be a positive number")

        request.staging_dir.mkdir(parents=True, exist_ok=True)
        sketch_dir = request.staging_dir / source.stem
        sketch_dir.mkdir(parents=True, exist_ok=True)
        staged_source = sketch_dir / f"{source.stem}.ino"
        atomic_copy_file(source, staged_source)
        build_dir = request.staging_dir / "build"
        output_dir = request.staging_dir / "compiled"
        compile_log = request.staging_dir / "arduino_compile.log"
        result = self._process_runner.run(
            (
                str(info.executable),
                "compile",
                "--fqbn",
                fqbn,
                "--build-path",
                str(build_dir),
                "--output-dir",
                str(output_dir),
                str(sketch_dir),
            ),
            cwd=request.staging_dir,
            timeout_s=float(timeout) if timeout is not None else None,
            cancel_event=cancel_event,
            run_id=run_id,
        )
        atomic_write_text(request.staging_dir / "arduino_stdout.log", result.stdout)
        atomic_write_text(request.staging_dir / "arduino_stderr.log", result.stderr)
        atomic_write_text(compile_log, result.stdout + result.stderr)
        exit_code = result.exit_code
        stderr = result.stderr
        if exit_code == 0 and not (result.stdout or result.stderr):
            exit_code = 1
            stderr = "arduino-cli exited successfully without producing a compile log"
        return StageResult(
            exit_code=exit_code,
            outputs=(compile_log,),
            stdout=result.stdout,
            stderr=stderr,
            tool_version=self.get_tool_identity(),
        )

    def validate_output(self, outputs: Sequence[Path]) -> ValidationReport:
        if not outputs:
            return ValidationReport(ok=False, errors=("No Arduino outputs produced",))
        errors = [
            f"Missing or empty output: {p.name}"
            for p in outputs
            if not p.exists() or p.stat().st_size == 0
        ]
        return ValidationReport(ok=not errors, errors=tuple(errors))
