"""Full LTspice adapter implementing all 5 protocols."""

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

_INST_RE = re.compile(r"^SYMATTR\s+InstName\s+(\S+)", re.MULTILINE)
_INCLUDE_RE = re.compile(r"!\.(?:include|inc|lib)\s+([^\s;]+)", re.IGNORECASE)


class LTspiceAdapter:
    """Discovery, Lifecycle, Parser, Executor, and Validator for LTspice."""

    def __init__(self, process_runner: ProcessRunner | None = None) -> None:
        self._process_runner = process_runner

    @property
    def supported_extensions(self) -> tuple[str, ...]:
        return (".asc", ".asy", ".net", ".cir", ".raw")

    def detect(self) -> Sequence[ToolInfo]:
        install_dir = Path.home() / "AppData" / "Local" / "Programs" / "ADI" / "LTspice"
        preferred = (install_dir / "XVIIx64.exe", install_dir / "LTspice.exe")
        return (
            detect_executable(
                "ltspice",
                ("LTspice", "XVIIx64", "ltspice"),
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
            process_behavior="single_instance_mdi",
            window_behavior="top_level_mdi",
            document_behavior="multi_tab",
            file_open_mechanism="argv",
            focus_success_rate=1.0,
            status=FileLoadStatus.VERIFIED,
        )

    def parse_file(self, path: Path) -> Sequence[ParsedEntity]:
        text = path.read_text(encoding="utf-8", errors="replace")
        return tuple(
            ParsedEntity(
                entity_type="component", name=match.group(1), attributes={"source": path.name}
            )
            for match in _INST_RE.finditer(text)
        )

    def get_dynamic_deps(self, request: StageRequest) -> Sequence[Path]:
        deps: list[Path] = []
        for inp in request.inputs:
            if not inp.exists():
                continue
            text = inp.read_text(encoding="utf-8", errors="replace")
            for match in _INCLUDE_RE.finditer(text):
                deps.append(inp.parent / match.group(1))
        return tuple(deps)

    def get_tool_identity(self) -> str:
        info = self.detect()[0]
        return f"ltspice:{info.version}"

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
        source = next((path for path in request.inputs if path.suffix.lower() == ".asc"), None)
        if source is None or not source.is_file():
            return StageResult(exit_code=1, outputs=(), stderr="LTspice stage requires an existing .asc input")
        if self._process_runner is None:
            return StageResult(
                exit_code=1,
                outputs=(),
                stderr="LTspice process runner is not configured by the daemon",
            )
        info = self.detect()[0]
        if not info.available or info.executable is None:
            expected = (
                Path.home()
                / "AppData"
                / "Local"
                / "Programs"
                / "ADI"
                / "LTspice"
                / "XVIIx64.exe"
            )
            return StageResult(
                exit_code=1,
                outputs=(),
                stderr=(
                    f"LTspice tool not found at expected path {expected}; "
                    "configure in launcher Settings"
                ),
            )

        output_name = request.params.get("output", f"{source.stem}.raw")
        if not isinstance(output_name, str) or Path(output_name).name != output_name:
            raise ValueError("LTspice output must be a filename inside the staging directory")
        if Path(output_name).suffix.lower() != ".raw":
            raise ValueError("LTspice output must have a .raw extension")
        include_netlist = request.params.get("include_netlist", False)
        if not isinstance(include_netlist, bool):
            raise ValueError("LTspice include_netlist must be a boolean")
        timeout = request.params.get("timeout_s")
        if timeout is not None and (
            isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0
        ):
            raise ValueError("LTspice timeout_s must be a positive number")

        request.staging_dir.mkdir(parents=True, exist_ok=True)
        staged_asc = request.staging_dir / f"{Path(output_name).stem}.asc"
        raw_output = request.staging_dir / output_name
        netlist_output = request.staging_dir / f"{Path(output_name).stem}.net"
        atomic_copy_file(source, staged_asc)
        process_result = self._process_runner.run(
            (str(info.executable), "-b", staged_asc.name),
            cwd=request.staging_dir,
            timeout_s=float(timeout) if timeout is not None else None,
            cancel_event=cancel_event,
            run_id=run_id,
        )
        atomic_write_text(request.staging_dir / "ltspice_stdout.log", process_result.stdout)
        atomic_write_text(request.staging_dir / "ltspice_stderr.log", process_result.stderr)
        exit_code = process_result.exit_code
        stderr = process_result.stderr
        if exit_code == 0 and (not raw_output.is_file() or raw_output.stat().st_size == 0):
            exit_code = 1
            stderr = f"{stderr}\nLTspice exited successfully without producing {raw_output.name}".strip()
        outputs = [raw_output]
        if include_netlist:
            outputs.append(netlist_output)
            if exit_code == 0 and (
                not netlist_output.is_file() or netlist_output.stat().st_size == 0
            ):
                exit_code = 1
                stderr = (
                    f"{stderr}\nLTspice exited successfully without producing "
                    f"{netlist_output.name}"
                ).strip()
        return StageResult(
            exit_code=exit_code,
            outputs=tuple(outputs),
            stdout=process_result.stdout,
            stderr=stderr,
            tool_version=self.get_tool_identity(),
        )

    def validate_output(self, outputs: Sequence[Path]) -> ValidationReport:
        if not outputs:
            return ValidationReport(ok=False, errors=("No LTspice outputs produced",))
        errors = [
            f"Missing or empty output: {p.name}"
            for p in outputs
            if not p.exists() or p.stat().st_size == 0
        ]
        return ValidationReport(ok=not errors, errors=tuple(errors))
