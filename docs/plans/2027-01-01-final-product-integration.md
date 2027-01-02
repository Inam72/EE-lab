# TASK: final product branch integration

## GOAL
Consolidate the four bit branches into one final-product branch, fix cross-bit seams without changing the frozen contracts or Step 0 budgets, and deliver the setup, verification, demo, runbook, end-to-end scenario, and initial benchmark baseline requested by the integration brief.

## FILES TO TOUCH
1. docs/plans/2027-01-01-final-product-integration.md, docs/plans/ACTIVE.md, docs/STATE.txt — this task's plan and append-only recovery record
2. docs/proposals/PROPOSAL-2027-01-01-integration.md — carry the owner-approved protected-path integration decision onto the final branch
3. All source, tests, fixtures, recipes, and docs already committed in the four linear feature commits ending at origin/feat/bit2-launcher
4. pyproject.toml and docs/LAYOUT.md — final configuration and frozen layout, only after related tests exist
5. scripts/setup-dev.ps1, scripts/verify.ps1, scripts/demo.ps1, docs/RUNBOOK.md, benchmarks.csv — requested product integration deliverables
6. tests/e2e/ and narrowly scoped tests/integration/ — new end-to-end coverage, written before implementation changes
7. Any directly coupled call sites needed to fix verified contract mismatches; protected-file approval is granted for this task, but do not change tests/step0 or alter budgets
8. A dependency proposal before any dependency metadata change or package installation, if source inspection proves a non-stdlib runtime dependency is required

## ORDER
1. Preserve earlier recovery notes; confirm the combined branch baseline and inspect all contracts/configuration.
2. Create integration/final-app at the exact bit2 head; run the combined tests before changing source.
3. Record the owner's authorization. If a runtime dependency is required, write its full proposal before changing pyproject.toml or installing it.
4. Add each new behavior test first and verify RED before implementation.
5. Implement missing setup/verification/demo/E2E/runbook/benchmark deliverables one file at a time, atomically, recording each completion in STATE.txt.
6. Fix only defects revealed in the requested integration paths; keep contracts and Step 0 thresholds fixed.
7. Run all unit, integration, E2E, and Step 0 tests; linters, strict type checks, repository checks, setup/verify/demo smoke paths; inspect benchmark provenance and final diff.
8. Commit only after all required checks pass; do not push without a separate request.

## TESTS
Start with the unmodified joined pytest baseline. Then test each new behavior before its implementation. Final verification: pytest including every Step 0 and E2E test, pre-commit if configured, pwsh scripts/verify.ps1, mypy --strict, ruff, import/no-print/no-sleep checks, and setup/demo smoke tests. Do not skip or edit tests/step0.

## RISKS
The joined tree may expose contract mismatches, uncollected Step 0 tests, missing GUI/runtime packages, and behavior requiring installed Windows engineering tools. A branch-local ledger is not proof of integrated correctness. Preserve launcher independence, deterministic/offline behavior, named-pipe-only IPC, database ownership, and all Step 0 budgets.

## ROLLBACK
Keep main and all remote branches untouched. Work only on integration/final-app. If blocked, preserve the worktree and append a precise BLOCKED/ABANDON event; never reset, force-push, or delete user/branch data.
