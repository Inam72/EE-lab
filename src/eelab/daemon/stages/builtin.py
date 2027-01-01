"""Built-in deterministic stage executors.

Covers: ERC, DRC, netlist, sim, parse, lint, params-gen, testpoint, pinout.
"""

from __future__ import annotations

import itertools
import json
from collections.abc import Mapping, Sequence
from pathlib import Path

from eelab.daemon.stages.base import atomic_write_text
from eelab.physics.cycle.analyze import analyze as cycle_analyze
from eelab.shared.adapters.protocols import ExecutorAdapter, StageRequest, StageResult
from eelab.shared.fingerprint import compute_content_fingerprint

BUILTIN_STAGES: tuple[str, ...] = (
    "erc",
    "drc",
    "netlist",
    "sim",
    "parse",
    "lint",
    "params-gen",
    "testpoint",
    "pinout",
)


class _DeterministicStageExecutor:
    """Offline deterministic stage executor producing canonical JSON artifacts."""

    def __init__(self, stage_name: str, tool_version: str = "builtin-0.1.0") -> None:
        self._stage_name = stage_name
        self._tool_version = tool_version

    def run_stage(self, request: StageRequest) -> StageResult:
        input_fp = compute_content_fingerprint(request.inputs)
        payload: dict[str, object] = {
            "stage": self._stage_name,
            "project_id": request.project_id,
            "input_fingerprint": input_fp,
            "tool_version": self._tool_version,
            "params": dict(sorted(request.params.items())),
        }
        if self._stage_name == "parse":
            report = cycle_analyze({"node_count": len(request.inputs) + 2, "edge_count": 3})
            payload["cycle_report"] = {
                "node_count": report.node_count,
                "edge_count": report.edge_count,
                "ok": report.ok,
                "summary": report.summary,
            }
        out_file = request.staging_dir / f"{self._stage_name}.json"
        atomic_write_text(out_file, json.dumps(payload, sort_keys=True, indent=2) + "\n")
        return StageResult(
            exit_code=0,
            outputs=(out_file,),
            stdout=f"{self._stage_name}: ok",
            deterministic=True,
            tool_version=self._tool_version,
        )

    def get_dynamic_deps(self, request: StageRequest) -> Sequence[Path]:
        return ()

    def get_tool_identity(self) -> str:
        return f"{self._stage_name}:{self._tool_version}"

    def get_config_files(self) -> Sequence[Path]:
        return ()

    def get_model_lib_dirs(self) -> Sequence[Path]:
        return ()


class NondeterministicTestExecutor:
    """Produces distinct output on each run (used to verify nondeterministic badge)."""

    def __init__(self) -> None:
        self._counter = itertools.count(1)

    def run_stage(self, request: StageRequest) -> StageResult:
        seq = next(self._counter)
        out_file = request.staging_dir / f"{request.stage_name}.json"
        atomic_write_text(out_file, json.dumps({"seq": seq, "stage": request.stage_name}) + "\n")
        return StageResult(exit_code=0, outputs=(out_file,), deterministic=True)


class BuiltinStageRegistry:
    """Maps stage names to deterministic built-in ExecutorAdapter instances."""

    def __init__(self, overrides: Mapping[str, ExecutorAdapter] | None = None) -> None:
        self._executors: dict[str, ExecutorAdapter] = {
            name: _DeterministicStageExecutor(name) for name in BUILTIN_STAGES
        }
        if overrides is not None:
            self._executors.update(overrides)

    def get(self, stage_name: str) -> ExecutorAdapter:
        if stage_name not in self._executors:
            raise KeyError(f"Unknown stage: {stage_name!r}")
        return self._executors[stage_name]

    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._executors.keys()))
