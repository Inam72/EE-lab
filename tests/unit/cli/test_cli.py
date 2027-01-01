from pathlib import Path

from cli.main import main


def test_cli_db_init_status_list_params_workspace_github(tmp_path: Path) -> None:
    state_dir = tmp_path / "state"
    proj_dir = tmp_path / "proj"
    proj_dir.mkdir()
    assert main(["--state-dir", str(state_dir), "db", "init"]) == 0
    assert (state_dir / "daemon.db").exists()

    assert main(["--state-dir", str(state_dir), "status", "--project", "p1"]) == 0
    assert main(["--state-dir", str(state_dir), "list"]) == 0
    assert main(["--state-dir", str(state_dir), "add", "ngspice", "--yes"]) == 0

    params_file = proj_dir / "params.toml"
    assert (
        main(
            [
                "--state-dir",
                str(state_dir),
                "params",
                "set",
                "VCC",
                "5.0",
                "--file",
                str(params_file),
            ]
        )
        == 0
    )
    assert main(["--state-dir", str(state_dir), "params", "show", "--file", str(params_file)]) == 0

    assert main(["--state-dir", str(state_dir), "workspace", "save", "lab1"]) == 0
    assert main(["--state-dir", str(state_dir), "workspace", "list"]) == 0
    assert main(["--state-dir", str(state_dir), "workspace", "restore", "lab1"]) == 0

    assert main(["--state-dir", str(state_dir), "lease", "COM11", "--tool", "arduino"]) == 0
    assert main(["--state-dir", str(state_dir), "release", "COM11", "--tool", "arduino"]) == 0

    assert main(["--state-dir", str(state_dir), "calc", "2*3+4"]) == 0
    assert main(["--state-dir", str(state_dir), "daemon", "status"]) == 0
    assert main(["--state-dir", str(state_dir), "github", "publish", "--dry-run"]) == 0
    assert main(["--state-dir", str(state_dir), "github", "push", "--dry-run"]) == 0
    assert main(["--state-dir", str(state_dir), "run", "erc", "--project", "p1"]) == 0
    assert main(["--state-dir", str(state_dir), "run-all", "--project", "p1"]) == 0
    assert main(["--state-dir", str(state_dir), "watch", "--project", "p1", "--once"]) == 0
    assert main(["--state-dir", str(state_dir), "snapshot", "--project", "p1", "--dry-run"]) == 0
    assert (
        main(
            [
                "--state-dir",
                str(state_dir),
                "report",
                "--project",
                "p1",
                "--out",
                str(tmp_path / "r.md"),
            ]
        )
        == 0
    )
    assert (tmp_path / "r.md").exists()
