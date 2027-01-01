# TASK: bit4-adapters-cli-mcp
STARTED: 2027-01-01
GOAL: Implement Bit 4 (5 adapter interfaces, 7 built-in adapters, recipes, shell/GitHub integration, serial lease helper, upgraded stdio MCP server, full eelab CLI, and test suites) using Python stdlib only.

## FILES TO TOUCH
1. docs/CONTRACTS.md — authoritative spec for 5 adapter interfaces, CLI commands, MCP errors/tools, security honesty
2. src/eelab/shared/adapters/protocols.py — extend to 5 adapter interfaces + probe/verification types (protected, Bit 4 owned)
3. src/eelab/adapters/ — base helpers, plugin capability deterrence hook, probes, 7 built-in adapters (ltspice, kicad, arduino, matlab, gnuradio, vscode, python), recipes loader, shell integration, github flow, serial lease manager
4. recipes/ — TOML recipes for ltspice, kicad, arduino, ngspice, openems, scikit-rf, sigrok, matlab, gnuradio, vscode, python
5. src/eelab/daemon/mcp/server.py — upgrade MCP server with 13 compact tools, structured error enum, UUID stable IDs, incremental since_event_id cursor, idempotency, session-scoped approval & expiry
6. src/cli/ — all eelab CLI subcommands (run, run-all, status, watch, add, list, params, workspace, snapshot, report, lease, release, daemon, mcp, github, db init, calc)
7. pyproject.toml — add `eelab` CLI script entry and `src/cli` package mapping (no new dependencies)
8. tests/unit/adapters/, tests/integration/adapters/, tests/unit/cli/, tests/unit/mcp/, tests/step0/mcp_*, tests/step0/adapters_*, tests/fixtures/

## ORDER
1. Plan, CONTRACTS.md, protocol tests -> protocols.py
2. Adapter tests -> base/probes/capability guardrails + 7 built-in adapters
3. Recipes + shell + github + lease tests -> implementations
4. MCP tests -> upgraded MCP server
5. CLI tests -> src/cli/
6. Full verification (pytest, mypy --strict, ruff, check_*.py)
7. Commit, push, open PR targeting main (or stacked on feat/bit1-daemon-core)

## RISKS
- Linux VM cannot execute live Windows registry edits (`HKCR\*\shell\OpenWithEELab`), `winget`, `LTspice.exe`, `kicad-cli`, or `arduino-cli`; adapter subprocess paths, registry spec builders, and installer flows are cleanly isolated and unit-tested with fixtures/mocks.
- `shared/adapters/protocols.py` is protected (owned by Bit 4); changes remain strictly backward-compatible with Bit 1.

## ROLLBACK
`git checkout feat/bit1-daemon-core && git branch -D feat/bit4-adapters-cli-mcp`
