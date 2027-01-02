from __future__ import annotations

import json
import shutil
import tomllib
from pathlib import Path

import pytest

from eelab.adapters.ltspice.adapter import LTspiceAdapter
from eelab.daemon.scheduler.scheduler import StageExecutionOutcome, StageScheduler
from eelab.daemon.scheduler.spawn import DaemonProcessRunner
from eelab.daemon.scheduler.state_machine import StageState
from eelab.daemon.state.db import DaemonDB
from eelab.daemon.stages.real_eda import PhysicsLintExecutor, SpiceRawParseExecutor
from eelab.launcher.ipc.client import DaemonIpcClient
from eelab.launcher.ui.theme import BADGE_COLORS

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "projects" / "rc_lowpass"


def test_real_ltspice_raw_parse_physics_lint_and_generations(tmp_path: Path) -> None:
    pytest.importorskip(
        "spicelib",
        reason="optional EDA dependency is required; setup tracked in #6 by @Inam72",
    )
    numpy = pytest.importorskip(
        "numpy",
        reason="optional EDA dependency is required; setup tracked in #6 by @Inam72",
    )
    adapter = LTspiceAdapter(process_runner=DaemonProcessRunner())
    tool = adapter.detect()[0]
    if not tool.available:
        pytest.skip("LTspice is unavailable; optional EDA setup tracked in #6 by @Inam72")

    project = tmp_path / "rc_lowpass"
    shutil.copytree(FIXTURE, project)
    metadata = json.loads((project / ".eelab.json").read_text(encoding="utf-8"))
    with (project / "pipeline.toml").open("rb") as stream:
        pipeline = tomllib.load(stream)
    project_id = str(metadata["project_id"])
    stage_configs = {str(stage["name"]): stage for stage in pipeline["stages"]}

    db = DaemonDB(tmp_path / "daemon.db")
    scheduler = StageScheduler(
        db=db,
        staging_root=project / "out" / ".gens",
        output_root=project / "out",
    )
    db.upsert_project(project_id, str(metadata["name"]), project)
    for stage in stage_configs.values():
        db.upsert_stage(
            project_id,
            str(stage["name"]),
            depends_on=tuple(stage["depends_on"]),
            auto=bool(stage["auto"]),
            tool_name=str(stage["executor"]),
            params=dict(stage.get("params", {})),
        )

    executors = {
        "sim": adapter,
        "parse": SpiceRawParseExecutor(),
        "lint": PhysicsLintExecutor(),
    }
    outcomes: dict[str, StageExecutionOutcome] = {}
    stage_outputs: dict[str, tuple[Path, ...]] = {}
    try:
        assert scheduler.ordered_stages(project_id) == ["sim", "parse", "lint"]
        for stage_name in scheduler.ordered_stages(project_id):
            stage_config = stage_configs[stage_name]
            params: dict[str, object] = dict(stage_config["params"])
            if stage_name == "sim":
                inputs = (project / str(stage_config["inputs"][0]),)
            elif stage_name == "parse":
                raw_file = next(path for path in stage_outputs["sim"] if path.suffix == ".raw")
                inputs = (raw_file,)
            else:
                inputs = (
                    *stage_outputs["sim"],
                    *stage_outputs["parse"],
                    project / "params.toml",
                )

            outcome = scheduler.run_stage(
                project_id,
                stage_name,
                inputs,
                executors[stage_name],
                params=params,
                tool_version=(
                    adapter.get_tool_identity() if stage_name == "sim" else "builtin-0.1.0"
                ),
            )
            assert outcome.state == StageState.SUCCEEDED, f"{stage_name}: {outcome}"
            assert outcome.output_fingerprint
            outcomes[stage_name] = outcome
            generation_dir = (
                project
                / "out"
                / ".gens"
                / project_id
                / stage_name
                / outcome.execution_identity[:16]
            )
            stage_outputs[stage_name] = tuple(
                generation_dir / Path(output).name
                for output in stage_config["outputs"]
            )

        sim_dir = stage_outputs["sim"][0].parent
        parse_dir = stage_outputs["parse"][0].parent
        lint_dir = stage_outputs["lint"][0].parent
        assert (sim_dir / "rc.raw").is_file() and (sim_dir / "rc.raw").stat().st_size > 0
        assert (sim_dir / "rc.net").is_file() and (sim_dir / "rc.net").stat().st_size > 0
        assert (parse_dir / "rc.npz").is_file() and (parse_dir / "rc.npz").stat().st_size > 0
        with numpy.load(parse_dir / "rc.npz", allow_pickle=False) as parsed:
            trace_names = parsed["trace_names"].tolist()
            assert "V(in)" in trace_names and "V(out)" in trace_names
            assert parsed["axis"].size > 0
            assert parsed["values"].shape[0] == len(trace_names)
        lint_report = json.loads((lint_dir / "lint.json").read_text(encoding="utf-8"))
        assert lint_report["pattern_name"] == "rc_lowpass"
        assert lint_report["verdict"] == "consistent"

        for stage_name, stage_config in stage_configs.items():
            for output_name, generated in zip(
                stage_config["outputs"], stage_outputs[stage_name], strict=True
            ):
                published = project / str(output_name)
                assert published.is_file() and published.stat().st_size > 0
                assert published.read_bytes() == generated.read_bytes()

        for stage_name, outcome in outcomes.items():
            status = db.execute_raw(
                "SELECT state, stale, last_run_id, last_generation, output_fingerprint "
                "FROM stage_status WHERE project_id = ? AND stage_name = ?",
                (project_id, stage_name),
            ).fetchone()
            generation = db.get_latest_generation(project_id, stage_name)
            assert status is not None and generation is not None
            assert status["state"] == "SUCCEEDED"
            assert status["stale"] == 0
            assert status["last_run_id"] == outcome.run_id == generation["run_id"]
            assert status["last_generation"] == generation["generation"]
            assert status["output_fingerprint"] == outcome.output_fingerprint

        lint_stage = next(
            stage for stage in db.list_stages(project_id) if stage["stage_name"] == "lint"
        )
        badge = DaemonIpcClient().handle_badge_event(lint_stage)
        assert badge.state == "fresh"
        assert BADGE_COLORS[badge.state] == "#22c55e"
    finally:
        db.close()
