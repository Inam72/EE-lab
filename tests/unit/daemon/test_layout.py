from pathlib import Path


def test_repo_has_required_core_files() -> None:
    required = (
        "agents.md",
        "pyproject.toml",
        "docs/LAYOUT.md",
        "docs/STATE.txt",
        "docs/plans/ACTIVE.md",
        "src/eelab/shared/fingerprint.py",
        "src/eelab/shared/adapters/protocols.py",
        "src/eelab/physics/cycle/analyze.py",
        "src/eelab/daemon/__main__.py",
        "src/eelab/daemon/state/schema.py",
        "src/eelab/daemon/ipc/security.py",
        "src/eelab/daemon/lifecycle/sandbox.py",
        "src/eelab/daemon/scheduler/state_machine.py",
        "src/eelab/daemon/scheduler/spawn.py",
        "scripts/check_no_print.py",
        "scripts/check_no_sleep.py",
        "scripts/check_imports.py",
        "scripts/check_commit_msg.py",
    )
    for rel in required:
        assert Path(rel).exists(), f"missing required file: {rel}"
