# TASK: real-tool flow and cancellation closure

## GOAL
Close the outstanding integration seams on `integration/final-app`: prove native-tool cancellation is daemon-owned, implement and test stdio cancellation for a persistent Python warm worker, and exercise a real LTspice RAW → spicelib parse → physics lint → fresh-stage flow. Add the directly requested setup, verification, demo, runbook, hook, and benchmark deliverables only where they can be validated without weakening existing gates.

## FILES TO TOUCH
1. `docs/plans/2027-01-02-real-tool-cancellation-e2e.md`, `docs/plans/ACTIVE.md`, `docs/STATE.txt` — plan and append-only recovery record
2. `docs/proposals/PROPOSAL-2027-01-02-spicelib.md` — dependency rationale before metadata edits or installation
3. Focused tests under `tests/integration/scheduler/`, `tests/integration/adapters/`, `tests/e2e/`, and `tests/unit/physics/` — tests first, never edit `tests/step0/`
4. `tests/fixtures/projects/rc_lowpass/` — `.eelab.json`, `pipeline.toml`, `rc.asc`, and `params.toml`
5. `src/eelab/daemon/scheduler/spawn.py`, `src/eelab/daemon/scheduler/scheduler.py`, `src/eelab/daemon/workers/python_worker.py`, and EDA executor/registry call sites directly needed for the tested flows
6. `docs/ARCHITECTURE.md`, `docs/RUNBOOK.md`, `docs/LAYOUT.md`, `scripts/setup-dev.ps1`, `scripts/verify.ps1`, `scripts/demo.ps1`, `.pre-commit-config.yaml`, `benchmarks.csv`, and `pyproject.toml` only as required by the requested verified product path
7. Never change protected schema/protocol/state-machine/security/sandbox files or any Step 0 test/budget; `.pre-commit-config.yaml` is owner-approved for this task

## ORDER
1. Preserve existing user edits and recovery notes; record this task plan and make it the active plan.
2. Research spicelib license/API and write its proposal before editing dependency metadata or installing it.
3. Write and run focused failing tests before implementation for native process cancellation and warm-worker cancel/reuse, plus the real-tool flow when LTspice is present.
4. Implement each file atomically and record its completion in `docs/STATE.txt` before starting the next file.
5. Add the RC project fixture and tested scheduler flow; require actual LTspice invocation, nonempty RAW/NPZ/lint outputs, committed generations, and non-stale stage state.
6. Document the native daemon-job and warm-worker stdio cancellation paths. Implement setup/verify/demo/runbook/pre-commit/benchmark work only to the extent the frozen layout, dependency policy, and unchanged Step 0 gate permit.
7. Run targeted tests, physics coverage, lint/type/repository checks, full tests, and clean-clone setup/verify. Report environmental or pre-existing blockers without skipping gates.
8. Commit only verified complete work, then push and open the requested PR; never force-push or bypass hooks.

## TESTS
Start with the recorded failing Windows baseline. Add cancellation and real-tool tests before implementation and confirm RED. Validate native job cancellation, warm-worker cancellation and reuse, actual LTspice execution when installed, parse/lint artifacts and database generations, physics coverage, all unit/integration/E2E/Step 0 tests, strict mypy, ruff, repository checks, setup/demo, and clean-clone verification.

## RISKS
The supplied LTspice XVII path is absent although a different LTspice executable is installed. spicelib is GPL-3.0 and its dependency impact requires review. PySide6 is not installed and the user previously deferred that bit. Step 0 imports the POSIX-only `resource` module on Windows; do not modify or skip Step 0 to hide this. Existing uncommitted user edits must remain intact.

## ROLLBACK
Do not discard existing changes or alter `main`/remote history. If a gate cannot be met, preserve the worktree, append a precise `BLOCKED` event to `docs/STATE.txt`, and do not claim the branch or PR is complete.
