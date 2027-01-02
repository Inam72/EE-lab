# Proposal: Integrate the four EE Lab bit branches

Date: 2027-01-01

## What's being integrated

Consolidate the exact heads of `feat/bit1-daemon-core`, `feat/bit4-adapters-cli-mcp`, `feat/bit3-physics`, and `feat/bit2-launcher`. Their ancestry is linear and the bit2 tip contains all four commits. This integration includes the protected paths listed in AGENTS.md §H3 and `tests/step0/`; no protected file or Step 0 test may be altered to hide a defect or lower a budget.

## Why

The requested final product requires all four layers. The clean `main` tip contains only the repository rules, while the feature branch tip contains the daemon, adapters/CLI/MCP, physics, and launcher implementations. A single combined branch is required to validate their contracts and the end-to-end user flow.

## What was inspected

The four remote heads and their commit ancestry, their plans/state ledgers, `docs/CONTRACTS.md`, and the branch file inventories. The bit2 head is `368f984`; it descends from bit3 `e75c1c4`, bit4 `7930f02`, bit1 `6ffb559`, and main `e8f775d`. The remote branches and main are not being rewritten.

The combined branch still needs the requested `scripts/setup-dev.ps1`, `scripts/verify.ps1`, `scripts/demo.ps1`, `docs/RUNBOOK.md`, `tests/e2e/`, and benchmark baseline. The combined test suite has not yet been verified.

## Risks and controls

- Protected security, schema, protocol, and state-machine files are owner-controlled. Proceed only within the explicit authorization recorded below; keep Step 0 budgets and tests unchanged.
- Contract mismatches may surface only in the combined run. Fix the implementation seam, not the frozen contract.
- Do not add runtime/build dependencies without a separate proposal covering stdlib alternatives, maintenance, license, security, and removal plan.
- Windows tool availability may limit full LTspice/EDA scenario verification; report that honestly rather than faking results.

## Owner authorization

Authorization received from the user on 2027-01-01: “do it you are the owner in my eyes go for it”. This permits the one-time integration of the protected branch contents for this task. It does not permit changing the frozen contract, modifying tests/step0 or lowering budgets, or bypassing failed checks.

## Recommendation and disposition

Proceed on `integration/final-app` using the existing linear branch history. Keep `main` and all remotes untouched. Create further dependency-specific proposals before dependency edits or installs. Do not claim merged/verified until the combined test and verification gates pass.
