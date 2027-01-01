"""Adapter protocols consumed by the daemon (PROTECTED).

Bit 4 implements concrete tool adapters; Bit 1 (daemon) consumes these
Protocol interfaces without depending on any concrete adapter implementation.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class ToolInfo:
    """Detected tool metadata returned by DiscoveryAdapter.detect()."""

    name: str
    executable: Path | None
    version: str
    available: bool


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


@runtime_checkable
class DiscoveryAdapter(Protocol):
    """Detects installed external EDA tools."""

    def detect(self) -> Sequence[ToolInfo]:
        """Return detected tool records."""


@runtime_checkable
class ExecutorAdapter(Protocol):
    """Executes a pipeline stage into a staging directory."""

    def run_stage(self, request: StageRequest) -> StageResult:
        """Execute the stage and return exit status and produced outputs."""


@runtime_checkable
class ParserAdapter(Protocol):
    """Parses design/simulation files into indexed entities."""

    def parse_file(self, path: Path) -> Sequence[ParsedEntity]:
        """Parse a file and return extracted entities."""


@runtime_checkable
class LifecycleAdapter(Protocol):
    """Probes, focuses, and launches external tool windows."""

    def is_running(self, tool_name: str) -> bool:
        """Return True if the tool process is currently running."""

    def find_window(self, tool_name: str) -> int | None:
        """Return native window handle if found, else None."""

    def focus(self, tool_name: str) -> bool:
        """Focus the tool window if running."""

    def launch(self, tool_name: str, args: Sequence[str] = ()) -> int | None:
        """Launch the tool and return PID if started."""
