"""Five adapter protocols shared between Bit 4 (adapters) and Bit 1 (daemon) (PROTECTED).

Each adapter implements the subset it needs:
- Launch-only tools (e.g. VS Code): DiscoveryAdapter + LifecycleAdapter.
- Full tools (e.g. LTspice, KiCad, Arduino): all five interfaces.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Protocol, runtime_checkable


class FileLoadStatus(StrEnum):
    """Verification outcome for verify_file_loaded(path)."""

    VERIFIED = "verified"
    INCONCLUSIVE = "inconclusive"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class ToolInfo:
    """Detected tool metadata returned by DiscoveryAdapter.detect()."""

    name: str
    executable: Path | None
    version: str
    available: bool


@dataclass(frozen=True)
class LifecycleProbe:
    """Recorded lifecycle probe metadata for an external tool."""

    tool_name: str
    process_behavior: str
    window_behavior: str
    document_behavior: str
    file_open_mechanism: str
    focus_success_rate: float
    status: FileLoadStatus

    def passes_gate(self) -> bool:
        """Only verified probes pass; inconclusive and unknown fail the gate."""
        return self.status == FileLoadStatus.VERIFIED and self.focus_success_rate > 0.0


@dataclass(frozen=True)
class StageRequest:
    """Input descriptor passed to ExecutorAdapter.run_stage()."""

    project_id: str
    stage_name: str
    inputs: tuple[Path, ...]
    staging_dir: Path
    params: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class StageResult:
    """Output descriptor returned by ExecutorAdapter.run_stage()."""

    exit_code: int
    outputs: tuple[Path, ...]
    stdout: str = ""
    stderr: str = ""
    deterministic: bool = True
    tool_version: str = "builtin-0.1.0"
    metrics: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class ParsedEntity:
    """Structured entity extracted from a design artifact."""

    entity_type: str
    name: str
    attributes: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class ValidationReport:
    """Outcome descriptor returned by ValidatorAdapter.validate_output()."""

    ok: bool
    errors: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()


@runtime_checkable
class DiscoveryAdapter(Protocol):
    """Detects installed external EDA tools."""

    def detect(self) -> Sequence[ToolInfo]:
        """Return detected tool records."""


@runtime_checkable
class LifecycleAdapter(Protocol):
    """Probes, focuses, launches, and verifies file loading for external tools."""

    def is_running(self, tool_name: str) -> bool:
        """Return True if the tool process is currently running."""

    def find_window(self, tool_name: str) -> int | None:
        """Return native window handle if found, else None."""

    def focus(self, tool_name: str) -> bool:
        """Focus the tool window if running."""

    def launch(self, tool_name: str, args: Sequence[str] = ()) -> int | None:
        """Launch the tool and return PID if started."""

    def verify_file_loaded(self, path: Path) -> FileLoadStatus:
        """Verify file loaded without relying solely on window title or mtime."""

    def probe_lifecycle(self, tool_name: str) -> LifecycleProbe:
        """Return recorded lifecycle probe metrics for the tool."""


@runtime_checkable
class ParserAdapter(Protocol):
    """Parses design/simulation files into indexed entities."""

    @property
    def supported_extensions(self) -> tuple[str, ...]:
        """File extensions supported by this parser (e.g. ('.asc',))."""

    def parse_file(self, path: Path) -> Sequence[ParsedEntity]:
        """Parse a file and return extracted entities."""


@runtime_checkable
class ExecutorAdapter(Protocol):
    """Executes a pipeline stage into a staging directory."""

    def run_stage(self, request: StageRequest) -> StageResult:
        """Execute the stage and return exit status and produced outputs."""

    def get_dynamic_deps(self, request: StageRequest) -> Sequence[Path]:
        """Return dynamically discovered input/include dependencies."""

    def get_tool_identity(self) -> str:
        """Return stable tool identity string (name + version)."""

    def get_config_files(self) -> Sequence[Path]:
        """Return configuration files that affect tool output."""

    def get_model_lib_dirs(self) -> Sequence[Path]:
        """Return model/symbol library directories referenced by the tool."""


@runtime_checkable
class ValidatorAdapter(Protocol):
    """Validates generated stage output artifacts."""

    def validate_output(self, outputs: Sequence[Path]) -> ValidationReport:
        """Validate produced outputs and return structured report."""
