"""Stage scheduler: DAG execution, atomic generation commits, cancellation, crash recovery."""

from __future__ import annotations

import logging
import shutil
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from eelab.daemon.scheduler.dag import downstream_stages, topological_order
from eelab.daemon.scheduler.state_machine import StageState, resolve_completion
from eelab.daemon.state.db import DaemonDB
from eelab.shared.adapters.protocols import ExecutorAdapter, StageRequest
from eelab.shared.fingerprint import (
    compute_content_fingerprint,
    compute_execution_identity,
    compute_output_fingerprint,
    is_deterministic,
)

log = logging.getLogger(__name__)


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

    def __init__(self, db: DaemonDB, staging_root: Path) -> None:
        self._db = db
        self._staging_root = staging_root
        self._staging_root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._cancel_flags: dict[tuple[str, str], threading.Event] = {}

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

    def request_cancel(self, project_id: str, stage_name: str) -> None:
        with self._lock:
            ev = self._cancel_flags.get((project_id, stage_name))
            if ev is not None:
                ev.set()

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
        if staging_dir.exists():
            shutil.rmtree(staging_dir)
        staging_dir.mkdir(parents=True, exist_ok=True)

        cancel_event = threading.Event()
        with self._lock:
            self._cancel_flags[(project_id, stage_name)] = cancel_event

        run_id = self._db.start_run(project_id, stage_name, content_fp, exec_id, staging_dir)
        self._db.append_audit(
            "STAGE_STARTED",
            "scheduler",
            {"project_id": project_id, "stage_name": stage_name, "run_id": run_id},
        )

        try:
            request = StageRequest(
                project_id=project_id,
                stage_name=stage_name,
                inputs=tuple(inputs),
                staging_dir=staging_dir,
                params=dict(params or {}),
            )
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
                self._cancel_flags.pop((project_id, stage_name), None)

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
