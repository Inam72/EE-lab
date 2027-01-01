# TASK: bit2-launcher-ui
STARTED: 2027-01-01T16:26:00Z
GOAL: Implement Bit 2 (Launcher UI, launcher.db, IPC client, daemon-independent launch path, and tests) in PySide6 strictly scoped to src/eelab/launcher/ and launcher tests.

## FILES TO TOUCH
1. .gitignore — ignore .venv, caches, build artifacts
2. pyproject.toml — minimal package/pytest/mypy config (PySide6 only runtime dep)
3. src/eelab/__init__.py — package root marker
4. src/eelab/launcher/__init__.py — launcher package marker
5. tests/unit/launcher/test_db_schema.py — unit tests for launcher.db schema, repository CRUD, and daemon.db read-only reader
6. tests/unit/launcher/test_ipc_client.py — unit tests for IPC pipe client protocol (show_ui, run_stage, cancel_stage, get_status, badge updates, dead daemon)
7. tests/unit/launcher/test_launch.py — unit tests for daemon-independent launch path and AdapterLifecycle delegation
8. tests/unit/launcher/test_palette.py — unit tests for Ctrl+K palette prefix parsing and action registry parity
9. tests/unit/launcher/test_ui_contract.py — headless Qt tests enforcing the non-negotiable UI contract
10. src/eelab/launcher/contracts.py — consumer-side Protocols for Bit 4 AdapterLifecycle and Bit 1 IPC message types
11. src/eelab/launcher/db/__init__.py — db package marker
12. src/eelab/launcher/db/schema.py — protected file owned by Bit 2: full launcher.db schema
13. src/eelab/launcher/db/repository.py — typed SQLite CRUD repository for launcher.db
14. src/eelab/launcher/db/daemon_reader.py — read-only reader for daemon.db (no false-positive pass badges when daemon dead)
15. src/eelab/launcher/ipc/__init__.py — ipc package marker
16. src/eelab/launcher/ipc/client.py — Windows named pipe IPC client with injectable transport
17. src/eelab/launcher/launch.py — daemon-independent tool launcher
18. src/eelab/launcher/ui/__init__.py — ui package marker
19. src/eelab/launcher/ui/theme.py — dark default, light theme, high-contrast, DPI-safe metrics, animation timings
20. src/eelab/launcher/ui/palette.py — Ctrl+K palette model and widget (prefixes ?, >, $, g:, plain text)
21. src/eelab/launcher/ui/widgets.py — BadgeDot, ToolTile, ProjectCard, ContextualPill, ActionStrip, InlineConfirmBar, ToastBanner, ShortcutOverlay
22. src/eelab/launcher/ui/settings_panel.py — inline Settings panel with exactly 4 tabs (General, Tools, Projects, About)
23. src/eelab/launcher/ui/main_window.py — QMainWindow enforcing full UI contract and keyboard bindings
24. src/eelab/launcher/__main__.py — eelab-ui entry point with instrumentation timing hooks
25. tests/integration/launcher/test_launcher_flows.py — click paths, resume, badges, dead daemon independence, inline panels
26. tests/step0/launcher_timing_test.py — cold start, warm launcher, warm reopen, interactive-ready timing tests

## ORDER
Tests first (items 5-9), then implementation (items 10-24), then integration & Step 0 tests (items 25-26), one file at a time with atomic writes and STATE.txt updates.

## TESTS
- tests/unit/launcher/test_db_schema.py — verifies all 7 required tables, CRUD, foreign keys, read-only daemon.db badge loading, no false-positive pass badges when daemon dead
- tests/unit/launcher/test_ipc_client.py — verifies \\.\pipe\eelab-{user} naming, show_ui, run_stage, cancel_stage, get_status, badge update callbacks, explicit handling when daemon absent
- tests/unit/launcher/test_launch.py — verifies focus() when running, launch(file, mode) via adapter, direct subprocess.Popen(shell=False) when daemon dead
- tests/unit/launcher/test_palette.py — verifies ?, >, $, g:, and plain text prefix classification and button parity
- tests/unit/launcher/test_ui_contract.py — verifies no menu bar/sidebar/welcome wizard/modals, 3 rows, 4 settings tabs, animations, shortcuts, tooltips on disabled buttons, contextual action strip visibility
- tests/integration/launcher/test_launcher_flows.py — verifies end-to-end click-to-launch, project badge inline panel, inline confirmation bar, toast slide, dark/light switch
- tests/step0/launcher_timing_test.py — verifies cold ≤ 2000ms p50, warm launcher ≤ 200ms p50, warm reopen ≤ 50ms p50, interactive ready

## RISKS
- Repo is empty (no Bit 1 daemon or Bit 4 adapters yet), so consumer-side Protocols in contracts.py define the expected interfaces until Bit 1 and Bit 4 land.
- This VM is Linux (Python 3.12), so Windows named pipe transport and Windows high-contrast registry APIs are isolated behind clean abstractions and unit-tested with mocks.
- Offscreen Qt rendering timings on Linux differ slightly from native Windows startup; timing tests measure real in-app instrumentation and external wall-clock stopwatch.

## ROLLBACK
`git revert <sha>` once committed, or delete untracked files added in this plan prior to commit.
