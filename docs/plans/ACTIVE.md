# TASK: bit1-daemon-core
STARTED: 2027-01-01
GOAL: Implement the EE Lab Bit 1 daemon core (src/eelab/daemon/), required shared contracts, physics stub interface, enforcement scripts, and test suites using Python stdlib only.

## FILES TO TOUCH
1. docs/LAYOUT.md — frozen repo layout reference
2. pyproject.toml — project metadata, pytest, mypy --strict, ruff config (stdlib-only runtime)
3. src/eelab/__init__.py — top-level package
4. src/eelab/shared/__init__.py — shared package
5. src/eelab/shared/fingerprint.py — content fingerprint, execution identity, output fingerprint, determinism check (protected)
6. src/eelab/shared/adapters/__init__.py — adapters namespace
7. src/eelab/shared/adapters/protocols.py — DiscoveryAdapter, ExecutorAdapter, ParserAdapter, LifecycleAdapter protocols (protected)
8. src/eelab/physics/__init__.py — physics package
9. src/eelab/physics/cycle/__init__.py — cycle package
10. src/eelab/physics/cycle/analyze.py — minimal deterministic cycle analysis contract consumed by daemon stages
11. src/eelab/daemon/__init__.py — daemon package
12. src/eelab/daemon/state/schema.py — daemon.db full SQLite schema (16 tables + FTS5) and migrations (protected)
13. src/eelab/daemon/state/db.py — thread-safe daemon.db access layer, append-only audit_log, atomic generation commits
14. src/eelab/daemon/ipc/security.py — Win32 DACL/SID builder, FILE_FLAG_FIRST_PIPE_INSTANCE constants, audit event enum (protected)
15. src/eelab/daemon/ipc/protocol.py — length-prefixed JSON framing, command validation, malformed JSON handling
16. src/eelab/daemon/ipc/server.py — named pipe IPC server (win32) and AF_UNIX test transport (POSIX, no TCP)
17. src/eelab/daemon/ipc/client.py — IPC client matching server transport
18. src/eelab/daemon/ipc/dispatch.py — command dispatch (show_ui, run_stage, cancel_stage, get_status, lease_port, release_port, ping, shutdown)
19. src/eelab/daemon/lifecycle/sandbox.py — Win32 Job Object flags and audit-hook deterrence (honest claims per C10) (protected)
20. src/eelab/daemon/lifecycle/manager.py — probes, focus, launch, per-tool lifecycle profiles
21. src/eelab/daemon/scheduler/state_machine.py — stage state machine and cancellation-vs-completion rules (protected)
22. src/eelab/daemon/scheduler/spawn.py — ONLY place subprocesses are created (CreateProcess CREATE_SUSPENDED -> Job -> ResumeThread contract)
23. src/eelab/daemon/scheduler/dag.py — DAG dependency ordering, cycle detection, stale propagation
24. src/eelab/daemon/scheduler/scheduler.py — stage execution, generation commit, cancellation, crash recovery on restart
25. src/eelab/daemon/watcher/usn.py — USN journal checkpoint tracking and catch-up interface
26. src/eelab/daemon/watcher/watcher.py — polling/observer interface, overflow handling (bytesRead == 0 -> reconcile), reconciliation
27. src/eelab/daemon/stages/base.py — stage registry and deterministic stage runner wrapper
28. src/eelab/daemon/stages/builtin.py — ERC, DRC, netlist, sim, parse, lint, params-gen, testpoint, pinout stages
29. src/eelab/daemon/workers/python_worker.py — stdio pipe warm worker manager (30min idle timeout, cancel signal)
30. src/eelab/daemon/workers/matlab_worker.py — MATLAB Engine wrapper interface (offline, graceful unavailable error)
31. src/eelab/daemon/mcp/server.py — stdio MCP server (compact tools, approval, session tracking)
32. src/eelab/daemon/__main__.py — eelabd process entry point (Qt-free, fast startup)
33. scripts/check_no_print.py — enforces C1
34. scripts/check_no_sleep.py — enforces C2
35. scripts/check_imports.py — enforces C5
36. scripts/check_commit_msg.py — enforces commit message format
37. tests/unit/daemon/ — unit tests (written first)
38. tests/integration/daemon/ — end-to-end pipeline, crash recovery, reconciliation, determinism, cancel-vs-complete tests
39. tests/step0/ — daemon budgets, pipe DACL contract, job object contract, audit schema, IPC framing, watchdog overflow

## ORDER
1. Config and layout docs
2. Tests first for each module group (verify failing before implementing)
3. Shared contracts & physics contract
4. Daemon state, IPC, lifecycle, scheduler, watcher, stages, workers, MCP, __main__
5. Enforcement scripts
6. Full verification (pytest, mypy --strict, ruff, check scripts)

## TESTS
- tests/unit/daemon/test_fingerprint.py
- tests/unit/daemon/test_state_db.py
- tests/unit/daemon/test_ipc_protocol.py
- tests/unit/daemon/test_state_machine.py
- tests/unit/daemon/test_dag_and_spawn.py
- tests/unit/daemon/test_watcher.py
- tests/unit/daemon/test_workers_and_mcp.py
- tests/unit/daemon/test_layout.py
- tests/integration/daemon/test_pipeline_e2e.py
- tests/step0/test_daemon_budgets.py
- tests/step0/test_ipc_dacl.py
- tests/step0/test_daemon_job_object.py
- tests/step0/test_daemon_audit_schema.py
- tests/step0/test_watchdog_reconciliation.py

## RISKS
- Development/verification VM is Linux (Python 3.12), not Windows (Python 3.14/3.13). Win32 ctypes paths (CreateNamedPipeW DACL, Job Object, CreateProcessW CREATE_SUSPENDED, USN journal) must be cleanly isolated and verified structurally/unit-tested here, with real Win32 execution validated on Windows CI.
- Owner requested adding missing files in an empty repo; protected file paths are newly created and clearly documented for owner review.

## ROLLBACK
`git checkout main && git branch -D feat/bit1-daemon-core`
