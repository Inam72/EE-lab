"""Full KiCad adapter implementing all 5 protocols."""

from __future__ import annotations

import json
import re
import threading
from collections.abc import Sequence
from pathlib import Path

from eelab.adapters.base import (
    ProcessRunner,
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

_SCH_REF_RE = re.compile(r'\(property\s+"Reference"\s+"([^"]+)"')
_PCB_FP_RE = re.compile(r'\(footprint\s+"([^"]+)"')


class KiCadAdapter:
    """Discovery, Lifecycle, Parser, Executor, and Validator for KiCad."""

    def __init__(self, process_runner: ProcessRunner | None = None) -> None:
        self._process_runner = process_runner

    @property
    def supported_extensions(self) -> tuple[str, ...]:
        return (".kicad_sch", ".kicad_pcb", ".kicad_pro")

    def detect(self) -> Sequence[ToolInfo]:
        install_dir = Path.home() / "AppData" / "Local" / "Programs" / "KiCad" / "10.0"
        preferred = (install_dir / "bin" / "kicad-cli.exe",)
        return (
            detect_executable(
                "kicad",
                ("kicad-cli", "kicad"),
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
            process_behavior="multi_window",
            window_behavior="top_level_per_editor",
            document_behavior="project_scoped",
            file_open_mechanism="argv",
            focus_success_rate=1.0,
            status=FileLoadStatus.VERIFIED,
        )

    def parse_file(self, path: Path) -> Sequence[ParsedEntity]:
        text = path.read_text(encoding="utf-8", errors="replace")
        if path.suffix == ".kicad_pcb":
            return tuple(
                ParsedEntity(
                    entity_type="footprint", name=m.group(1), attributes={"source": path.name}
                )
                for m in _PCB_FP_RE.finditer(text)
            )
        return tuple(
            ParsedEntity(entity_type="component", name=m.group(1), attributes={"source": path.name})
            for m in _SCH_REF_RE.finditer(text)
        )

    def get_dynamic_deps(self, request: StageRequest) -> Sequence[Path]:
        return ()

    def get_tool_identity(self) -> str:
        info = self.detect()[0]
        return f"kicad:{info.version}"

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
        commands: dict[str, tuple[str, ...]] = {
            "erc": ("sch", "erc", "--format", "json"),
            "drc": ("pcb", "drc", "--format", "json"),
            "netlist": ("sch", "export", "netlist", "--format", "spice"),
        }
        command = commands.get(request.stage_name)
        if command is None:
            return StageResult(
                exit_code=1,
                outputs=(),
                stderr=f"Unsupported KiCad stage: {request.stage_name}",
            )
        expected_suffix = ".kicad_pcb" if request.stage_name == "drc" else ".kicad_sch"
        source = next(
            (path for path in request.inputs if path.suffix.lower() == expected_suffix),
            None,
        )
        if source is None or not source.is_file():
            return StageResult(
                exit_code=1,
                outputs=(),
                stderr=f"KiCad {request.stage_name} stage requires an existing {expected_suffix} input",
            )
        if self._process_runner is None:
            return StageResult(
                exit_code=1,
                outputs=(),
                stderr="KiCad process runner is not configured by the daemon",
            )
        info = self.detect()[0]
        if not info.available or info.executable is None:
            expected = (
                Path.home()
                / "AppData"
                / "Local"
                / "Programs"
                / "KiCad"
                / "10.0"
                / "bin"
                / "kicad-cli.exe"
            )
            return StageResult(
                exit_code=1,
                outputs=(),
                stderr=(
                    f"KiCad CLI not found at expected path {expected}; "
                    "configure in launcher Settings"
                ),
            )

        default_name = {
            "erc": "erc.json",
            "drc": "drc.json",
            "netlist": "netlist.cir",
        }[request.stage_name]
        output_name = request.params.get("output", default_name)
        if not isinstance(output_name, str) or Path(output_name).name != output_name:
            raise ValueError("KiCad output must be a filename inside the staging directory")
        timeout = request.params.get("timeout_s")
        if timeout is not None and (
            isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0
        ):
            raise ValueError("KiCad timeout_s must be a positive number")

        request.staging_dir.mkdir(parents=True, exist_ok=True)
        output = request.staging_dir / output_name
        argv = (
            str(info.executable),
            *command,
            "--output",
            str(output),
            str(source),
        )
        result = self._process_runner.run(
            argv,
            cwd=request.staging_dir,
            timeout_s=float(timeout) if timeout is not None else None,
            cancel_event=cancel_event,
            run_id=run_id,
        )
        atomic_write_text(request.staging_dir / "kicad_stdout.log", result.stdout)
        atomic_write_text(request.staging_dir / "kicad_stderr.log", result.stderr)
        exit_code = result.exit_code
        stderr = result.stderr
        if exit_code == 0 and (not output.is_file() or output.stat().st_size == 0):
            exit_code = 1
            stderr = f"{stderr}\nKiCad exited successfully without producing {output.name}".strip()
        elif exit_code == 0 and request.stage_name in {"erc", "drc"}:
            try:
                payload: object = json.loads(output.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                exit_code = 1
                stderr = f"{stderr}\nKiCad produced an invalid JSON report: {exc}".strip()
            else:
                if not isinstance(payload, dict):
                    exit_code = 1
                    stderr = f"{stderr}\nKiCad report must contain a JSON object".strip()
        elif exit_code == 0 and request.stage_name == "netlist":
            if not output.read_text(encoding="utf-8").strip().lower().endswith(".end"):
                exit_code = 1
                stderr = f"{stderr}\nKiCad produced an invalid SPICE netlist".strip()
        return StageResult(
            exit_code=exit_code,
            outputs=(output,),
            stdout=result.stdout,
            stderr=stderr,
            tool_version=self.get_tool_identity(),
        )

    def validate_output(self, outputs: Sequence[Path]) -> ValidationReport:
        if not outputs:
            return ValidationReport(ok=False, errors=("No KiCad outputs produced",))
        errors = [
            f"Missing or empty output: {p.name}"
            for p in outputs
            if not p.exists() or p.stat().st_size == 0
        ]
        return ValidationReport(ok=not errors, errors=tuple(errors))
