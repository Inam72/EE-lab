"""Stage scheduler: DAG execution, atomic generation commits, cancellation, crash recovery."""

from __future__ import annotations

import logging
import shutil
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

from eelab.adapters.base import atomic_copy_file
from eelab.daemon.scheduler.dag import downstream_stages, topological_order
from eelab.daemon.scheduler.state_machine import StageState, resolve_completion
from eelab.daemon.state.db import DaemonDB
from eelab.shared.adapters.protocols import ExecutorAdapter, StageRequest, StageResult
from eelab.shared.fingerprint import (
    compute_content_fingerprint,
    compute_execution_identity,
    compute_output_fingerprint,
    is_deterministic,
)

log = logging.getLogger(__name__)


@runtime_checkable
class CancellableExecutor(Protocol):
    """Executor with an active cancellation route owned by its hosting process."""

    def run_stage_cancellable(
        self,
        request: StageRequest,
        cancel_event: threading.Event,
        run_id: int,
    ) -> StageResult: ...

    def cancel_run(self, run_id: int) -> None: ...


@dataclass(frozen=True)
class StageExecutionOutcome:
    """Result returned by StageScheduler.run_stage()."""

    project_id: str
    stage_name: str
    state: StageState
    run_id: int
    generation: int | None
    content_fingerprint: str
    execution_identity: str
    output_fingerprint: str | None
    deterministic: bool


class StageScheduler:
    """Coordinates stage runs, atomic generation commits, and restart recovery."""

    def __init__(
        self,
        db: DaemonDB,
        staging_root: Path,
        output_root: Path | None = None,
    ) -> None:
        self._db = db
        self._staging_root = staging_root
        self._output_root = output_root
        self._staging_root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._cancel_flags: dict[tuple[str, str], threading.Event] = {}
        self._active_run_ids: dict[tuple[str, str], int] = {}
        self._active_executors: dict[tuple[str, str], ExecutorAdapter] = {}

    def recover_on_startup(self) -> list[tuple[str, str]]:
        """Mark incomplete runs CRASHED, delete staging dirs, return auto-reschedule list."""
        incomplete = self._db.get_incomplete_runs()
        to_reschedule: list[tuple[str, str]] = []
        for entry in incomplete:
            raw_run_id = entry["run_id"]
            run_id = int(raw_run_id) if isinstance(raw_run_id, (int, str)) else 0
            project_id = str(entry["project_id"])
            stage_name = str(entry["stage_name"])
            staging_raw = entry["staging_dir"]
            if isinstance(staging_raw, str):
                staging_path = Path(staging_raw)
                if staging_path.exists():
                    shutil.rmtree(staging_path)
            self._db.finish_run(
                run_id=run_id,
                project_id=project_id,
                stage_name=stage_name,
                state=StageState.CRASHED.value,
                exit_code=-1,
                error_message="daemon restarted mid-stage",
            )
            self._db.append_audit(
                "STAGE_CRASHED",
                "scheduler",
                {"project_id": project_id, "stage_name": stage_name, "run_id": run_id},
            )
            stages = {str(s["stage_name"]): s for s in self._db.list_stages(project_id)}
            stage_info = stages.get(stage_name)
            if stage_info is not None and bool(stage_info["auto"]):
                to_reschedule.append((project_id, stage_name))
        return to_reschedule

    def request_cancel(self, project_id: str, stage_name: str) -> bool:
        key = (project_id, stage_name)
        with self._lock:
            cancel_event = self._cancel_flags.get(key)
            run_id = self._active_run_ids.get(key)
            executor = self._active_executors.get(key)
        if cancel_event is None:
            return False
        cancel_event.set()
        if run_id is not None and self._db.request_run_cancel(run_id, project_id, stage_name):
            if isinstance(executor, CancellableExecutor):
                executor.cancel_run(run_id)
        return True

    def run_stage(
        self,
        project_id: str,
        stage_name: str,
        inputs: Sequence[Path],
        executor: ExecutorAdapter,
        params: Mapping[str, object] | None = None,
        tool_version: str = "builtin-0.1.0",
        cancel_requested_before_finish: bool = False,
    ) -> StageExecutionOutcome:
        """Run one stage end-to-end with fingerprinting and atomic generation commit."""
        content_fp = compute_content_fingerprint(inputs)
        exec_id = compute_execution_identity(stage_name, tool_version, content_fp, params)
        staging_dir = self._staging_root / project_id / stage_name / exec_id[:16]
        key = (project_id, stage_name)

        cancel_event = threading.Event()
        with self._lock:
            if key in self._cancel_flags:
                raise RuntimeError(f"Stage {stage_name!r} is already running for project {project_id!r}")
            if staging_dir.exists():
                shutil.rmtree(staging_dir)
            staging_dir.mkdir(parents=True, exist_ok=True)
            run_id = self._db.start_run(project_id, stage_name, content_fp, exec_id, staging_dir)
            self._cancel_flags[key] = cancel_event
            self._active_run_ids[key] = run_id
            self._active_executors[key] = executor

        try:
            self._db.append_audit(
                "STAGE_STARTED",
                "scheduler",
                {"project_id": project_id, "stage_name": stage_name, "run_id": run_id},
            )
            if cancel_event.is_set():
                self._db.request_run_cancel(run_id, project_id, stage_name)
            request = StageRequest(
                project_id=project_id,
                stage_name=stage_name,
                inputs=tuple(inputs),
                staging_dir=staging_dir,
                params=dict(params or {}),
            )
            if cancel_event.is_set():
                result = StageResult(
                    exit_code=-1,
                    outputs=(),
                    stderr="Stage cancelled before execution",
                )
            elif isinstance(executor, CancellableExecutor):
                result = executor.run_stage_cancellable(request, cancel_event, run_id)
            else:
                result = executor.run_stage(request)
            was_cancelled = (
                cancel_requested_before_finish or cancel_event.is_set()
            )
            effective_state = (
                StageState.CANCELLED_REQUESTED if was_cancelled else StageState.RUNNING
            )
            final_state = resolve_completion(effective_state, result.exit_code)

            if final_state == StageState.SUCCEEDED:
                output_fp = compute_output_fingerprint(result.outputs)
                if self._output_root is not None:
                    try:
                        self._publish_outputs(stage_name, result.outputs)
                    except OSError as exc:
                        error_message = f"Failed to publish stage outputs: {exc}"
                        self._db.finish_run(
                            run_id=run_id,
                            project_id=project_id,
                            stage_name=stage_name,
                            state=StageState.FAILED.value,
                            exit_code=1,
                            error_message=error_message,
                        )
                        self._db.append_audit(
                            "STAGE_FAILED",
                            "scheduler",
                            {
                                "project_id": project_id,
                                "stage_name": stage_name,
                                "run_id": run_id,
                                "error": error_message,
                            },
                        )
                        return StageExecutionOutcome(
                            project_id=project_id,
                            stage_name=stage_name,
                            state=StageState.FAILED,
                            run_id=run_id,
                            generation=None,
                            content_fingerprint=content_fp,
                            execution_identity=exec_id,
                            output_fingerprint=None,
                            deterministic=result.deterministic,
                        )
                prev_gen = self._db.get_latest_generation(project_id, stage_name)
                det = result.deterministic
                if prev_gen is not None and str(prev_gen["execution_identity"]) == exec_id:
                    det = det and is_deterministic(
                        str(prev_gen["output_fingerprint"]), output_fp
                    )
                gen = self._db.commit_generation(
                    project_id=project_id,
                    stage_name=stage_name,
                    run_id=run_id,
                    content_fingerprint=content_fp,
                    execution_identity=exec_id,
                    output_fingerprint=output_fp,
                    deterministic=det,
                )
                self._db.append_audit(
                    "GENERATION_COMMITTED",
                    "scheduler",
                    {
                        "project_id": project_id,
                        "stage_name": stage_name,
                        "generation": gen,
                        "deterministic": det,
                    },
                )
                self._db.append_audit(
                    "STAGE_SUCCEEDED",
                    "scheduler",
                    {"project_id": project_id, "stage_name": stage_name, "run_id": run_id},
                )
                return StageExecutionOutcome(
                    project_id=project_id,
                    stage_name=stage_name,
                    state=final_state,
                    run_id=run_id,
                    generation=gen,
                    content_fingerprint=content_fp,
                    execution_identity=exec_id,
                    output_fingerprint=output_fp,
                    deterministic=det,
                )

            self._db.finish_run(
                run_id=run_id,
                project_id=project_id,
                stage_name=stage_name,
                state=final_state.value,
                exit_code=result.exit_code,
                error_message=result.stderr or None,
            )
            audit_event = (
                "STAGE_CANCELLED" if final_state == StageState.CANCELLED else "STAGE_FAILED"
            )
            self._db.append_audit(
                audit_event,
                "scheduler",
                {"project_id": project_id, "stage_name": stage_name, "run_id": run_id},
            )
            if final_state == StageState.CANCELLED and staging_dir.exists():
                shutil.rmtree(staging_dir)
            return StageExecutionOutcome(
                project_id=project_id,
                stage_name=stage_name,
                state=final_state,
                run_id=run_id,
                generation=None,
                content_fingerprint=content_fp,
                execution_identity=exec_id,
                output_fingerprint=None,
                deterministic=result.deterministic,
            )
        finally:
            with self._lock:
                self._cancel_flags.pop(key, None)
                self._active_run_ids.pop(key, None)
                self._active_executors.pop(key, None)

    def mark_stale_downstream(self, project_id: str, changed_stage: str) -> set[str]:
        """Mark changed_stage and all transitive dependents stale in daemon.db."""
        stages = self._db.list_stages(project_id)
        graph: dict[str, list[str]] = {
            str(s["stage_name"]): [
                str(d) for d in (s["depends_on"] if isinstance(s["depends_on"], list) else [])
            ]
            for s in stages
        }
        affected = {changed_stage} | downstream_stages(graph, changed_stage)
        for name in sorted(affected):
            self._db.mark_stage_stale(project_id, name)
            self._db.append_audit(
                "STAGE_STALE",
                "scheduler",
                {"project_id": project_id, "stage_name": name},
            )
        return affected

    def ordered_stages(self, project_id: str) -> list[str]:
        stages = self._db.list_stages(project_id)
        graph: dict[str, list[str]] = {
            str(s["stage_name"]): [
                str(d) for d in (s["depends_on"] if isinstance(s["depends_on"], list) else [])
            ]
            for s in stages
        }
        return topological_order(graph)

    def _publish_outputs(self, stage_name: str, outputs: Sequence[Path]) -> None:
        if self._output_root is None:
            raise RuntimeError("Output publishing requires an output root")
        if Path(stage_name).name != stage_name:
            raise ValueError(f"Invalid stage name for output publication: {stage_name!r}")
        for source in outputs:
            if not source.is_file():
                raise FileNotFoundError(f"Stage output is missing: {source}")
            atomic_copy_file(source, self._output_root / stage_name / source.name)
