from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

from eelab.daemon.scheduler.scheduler import StageExecutionOutcome, StageScheduler
from eelab.daemon.scheduler.spawn import SpawnResult, SpawnSpec, cancel_process, run_process
from eelab.daemon.scheduler.state_machine import StageState
from eelab.daemon.state.db import DaemonDB
from eelab.daemon.workers.python_worker import PythonWarmWorker


def _wait_for_file(path: Path, timeout_s: float) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if path.exists():
            return True
        threading.Event().wait(0.01)
    return path.exists()


def test_native_process_cancellation_terminates_the_job(tmp_path: Path) -> None:
    started = tmp_path / "native-started"
    source = (
        "from pathlib import Path; from threading import Event; "
        f"Path({str(started)!r}).write_text('ready'); Event().wait(30)"
    )
    result_box: list[SpawnResult] = []

    process_thread = threading.Thread(
        target=lambda: result_box.append(
            run_process(
                SpawnSpec(argv=(sys.executable, "-c", source), timeout_s=10.0),
                run_id="native-cancel-test",
            )
        )
    )
    start = time.monotonic()
    process_thread.start()
    assert _wait_for_file(started, 5.0), "native child did not start"
    assert cancel_process("native-cancel-test") is True
    process_thread.join(timeout=1.0)
    elapsed = time.monotonic() - start

    assert not process_thread.is_alive(), "native job was not terminated"
    result = result_box[0]
    assert result.cancelled is True
    assert result.exit_code != 0
    assert started.exists()
    assert elapsed < 1.5


def test_warm_worker_cancel_cleans_stage_and_worker_is_reusable(tmp_path: Path) -> None:
    project_id = "warm-worker-project"
    project = tmp_path / "project"
    project.mkdir()
    design = project / "input.txt"
    design.write_text("input", encoding="utf-8")
    started = tmp_path / "worker-started"
    db = DaemonDB(tmp_path / "daemon.db")
    scheduler = StageScheduler(db=db, staging_root=tmp_path / "staging")
    worker = PythonWarmWorker()
    failure: list[Exception] = []
    outcome_box: list[StageExecutionOutcome] = []

    db.upsert_project(project_id, "Warm worker", project)
    db.upsert_stage(project_id, "python", auto=True, tool_name="python")
    long_code = (
        "from pathlib import Path; from threading import Event; "
        f"Path({str(started)!r}).write_text('ready'); Event().wait(30)"
    )

    def run_long_stage() -> None:
        try:
            outcome_box.append(
                scheduler.run_stage(
                    project_id,
                    "python",
                    [design],
                    worker,
                    params={
                        "argv": [sys.executable, "-c", long_code],
                        "outputs": [],
                    },
                )
            )
        except Exception as exc:
            failure.append(exc)

    thread = threading.Thread(target=run_long_stage)
    try:
        thread.start()
        assert _wait_for_file(started, 5.0), "warm-worker child did not start"
        scheduler.request_cancel(project_id, "python")
        thread.join(timeout=3.0)

        assert not thread.is_alive(), "cancel did not stop the active stage"
        assert not failure, f"stage execution failed: {failure}"
        cancelled = outcome_box[0]
        assert cancelled.state == StageState.CANCELLED
        run = db.execute_raw(
            "SELECT state, staging_dir FROM runs WHERE run_id = ?",
            (cancelled.run_id,),
        ).fetchone()
        assert run is not None
        assert run["state"] == StageState.CANCELLED.value
        assert not Path(str(run["staging_dir"])).exists()
        assert worker.is_running

        short_code = "from pathlib import Path; Path('usable.txt').write_text('ok')"
        succeeded = scheduler.run_stage(
            project_id,
            "python",
            [design],
            worker,
            params={
                "argv": [sys.executable, "-c", short_code],
                "outputs": ["usable.txt"],
            },
        )
        assert succeeded.state == StageState.SUCCEEDED
        output = (
            tmp_path
            / "staging"
            / project_id
            / "python"
            / succeeded.execution_identity[:16]
            / "usable.txt"
        )
        assert output.read_text(encoding="utf-8") == "ok"
        assert worker.is_running
    finally:
        thread.join(timeout=1.0)
        worker.close()
        db.close()
