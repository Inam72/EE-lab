from pathlib import Path

from eelab.daemon.scheduler.scheduler import StageScheduler
from eelab.daemon.scheduler.state_machine import StageState
from eelab.daemon.stages.builtin import BuiltinStageRegistry, NondeterministicTestExecutor
from eelab.daemon.state.db import DaemonDB
from eelab.daemon.watcher.watcher import FileReconciler


def test_end_to_end_pipeline_and_determinism(tmp_path: Path) -> None:
    proj = tmp_path / "project"
    proj.mkdir()
    sch = proj / "amp.kicad_sch"
    sch.write_text("(kicad_sch (symbol R1) (symbol C1))", encoding="utf-8")

    db = DaemonDB(tmp_path / "daemon.db")
    scheduler = StageScheduler(db=db, staging_root=tmp_path / "staging")
    registry = BuiltinStageRegistry()
    try:
        db.upsert_project("p1", "Amp", proj)
        pipeline = [
            ("erc", ()),
            ("netlist", ("erc",)),
            ("sim", ("netlist",)),
            ("parse", ("sim",)),
            ("lint", ("parse",)),
        ]
        for name, deps in pipeline:
            db.upsert_stage("p1", name, depends_on=deps, auto=True)

        assert scheduler.ordered_stages("p1") == ["erc", "netlist", "sim", "parse", "lint"]

        prev_outputs: list[Path] = [sch]
        first_fingerprints: dict[str, str] = {}
        for name in scheduler.ordered_stages("p1"):
            outcome = scheduler.run_stage(
                project_id="p1",
                stage_name=name,
                inputs=prev_outputs,
                executor=registry.get(name),
            )
            assert outcome.state == StageState.SUCCEEDED
            assert outcome.generation == 1
            assert outcome.output_fingerprint is not None
            assert outcome.deterministic is True
            first_fingerprints[name] = outcome.output_fingerprint
            gen_dir = tmp_path / "staging" / "p1" / name / outcome.execution_identity[:16]
            prev_outputs = sorted(p for p in gen_dir.iterdir() if p.is_file())

        # Re-run ERC on identical inputs -> identical output fingerprint
        erc_again = scheduler.run_stage("p1", "erc", [sch], registry.get("erc"))
        assert erc_again.output_fingerprint == first_fingerprints["erc"]
        assert erc_again.deterministic is True
        assert erc_again.generation == 2

        # Nondeterministic stage -> badge marked nondeterministic
        nondet = NondeterministicTestExecutor()
        r1 = scheduler.run_stage("p1", "lint", [sch], nondet)
        r2 = scheduler.run_stage("p1", "lint", [sch], nondet)
        assert r1.output_fingerprint != r2.output_fingerprint
        assert r2.deterministic is False
        stages = {str(s["stage_name"]): s for s in db.list_stages("p1")}
        assert stages["lint"]["deterministic_badge"] == "nondeterministic"
    finally:
        db.close()


def test_crash_recovery_marks_crashed_and_deletes_staging(tmp_path: Path) -> None:
    db = DaemonDB(tmp_path / "daemon.db")
    staging_root = tmp_path / "staging"
    stale_dir = staging_root / "p1" / "erc" / "aborted"
    stale_dir.mkdir(parents=True)
    (stale_dir / "partial.out").write_text("partial", encoding="utf-8")

    try:
        db.upsert_project("p1", "Amp", tmp_path)
        db.upsert_stage("p1", "erc", auto=True)
        run_id = db.start_run("p1", "erc", "cfp", "eid", staging_dir=stale_dir)

        scheduler = StageScheduler(db=db, staging_root=staging_root)
        reschedule = scheduler.recover_on_startup()
        assert ("p1", "erc") in reschedule
        assert not stale_dir.exists()
        stages = {str(s["stage_name"]): s for s in db.list_stages("p1")}
        assert stages["erc"]["state"] == "CRASHED"
        assert db.get_incomplete_runs() == []
        assert run_id > 0
    finally:
        db.close()


def test_cancellation_vs_completion_and_reconciliation(tmp_path: Path) -> None:
    proj = tmp_path / "proj"
    proj.mkdir()
    sch = proj / "demo.kicad_sch"
    sch.write_text("v1", encoding="utf-8")

    db = DaemonDB(tmp_path / "daemon.db")
    scheduler = StageScheduler(db=db, staging_root=tmp_path / "staging")
    registry = BuiltinStageRegistry()
    try:
        db.upsert_project("p1", "Demo", proj)
        db.upsert_stage("p1", "erc", auto=True)
        db.upsert_stage("p1", "netlist", depends_on=("erc",), auto=True)

        # Cancel requested, but executor exits 0 -> SUCCEEDED and generation committed
        ok_outcome = scheduler.run_stage(
            "p1",
            "erc",
            [sch],
            registry.get("erc"),
            cancel_requested_before_finish=True,
        )
        assert ok_outcome.state == StageState.SUCCEEDED
        assert ok_outcome.generation == 1

        # Reconcile offline edit -> marks downstream stale
        reconciler = FileReconciler(db)
        reconciler.reconcile("p1", proj)
        sch.write_text("v2", encoding="utf-8")
        diff = reconciler.reconcile("p1", proj)
        assert "demo.kicad_sch" in diff.modified
        affected = scheduler.mark_stale_downstream("p1", "erc")
        assert affected == {"erc", "netlist"}
        stages = {str(s["stage_name"]): s for s in db.list_stages("p1")}
        assert stages["erc"]["stale"] is True
        assert stages["netlist"]["stale"] is True
    finally:
        db.close()
