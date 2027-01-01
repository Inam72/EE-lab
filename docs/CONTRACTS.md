# EE Lab Contracts (Bit 4 ↔ Bit 1)

## 1. Five Adapter Interfaces (`src/eelab/shared/adapters/protocols.py`)

Each tool adapter implements only the subset it needs:
- Launch-only tool (e.g. VS Code): `DiscoveryAdapter` + `LifecycleAdapter`
- Full tool (e.g. LTspice, KiCad, Arduino): all 5 interfaces

1. **`DiscoveryAdapter`**
   - `detect() -> Sequence[ToolInfo]`
2. **`LifecycleAdapter`**
   - `is_running(tool_name: str) -> bool`
   - `find_window(tool_name: str) -> int | None`
   - `focus(tool_name: str) -> bool`
   - `launch(tool_name: str, args: Sequence[str] = ()) -> int | None`
   - `verify_file_loaded(path: Path) -> FileLoadStatus` (`verified` | `inconclusive` | `unknown` — never title-bar-only or mtime-only)
   - `probe_lifecycle(tool_name: str) -> LifecycleProbe`
3. **`ParserAdapter`**
   - `supported_extensions: tuple[str, ...]`
   - `parse_file(path: Path) -> Sequence[ParsedEntity]`
4. **`ExecutorAdapter`**
   - `run_stage(request: StageRequest) -> StageResult`
   - `get_dynamic_deps(request: StageRequest) -> Sequence[Path]`
   - `get_tool_identity() -> str`
   - `get_config_files() -> Sequence[Path]`
   - `get_model_lib_dirs() -> Sequence[Path]`
5. **`ValidatorAdapter`**
   - `validate_output(outputs: Sequence[Path]) -> ValidationReport`

## 2. MCP Server (`eelab mcp`, stdio only, no network)

Compact tools (each response kept concise under token budget):
`list_projects`, `project_status`, `stage_detail`, `run_stage`, `cancel_stage`,
`entities`, `file_meta`, `file_content`, `calc`, `lint`, `params`, `workspaces`,
`datasheet_lookup`.

Structured error enum:
`PROJECT_NOT_FOUND`, `STAGE_NOT_FOUND`, `STAGE_BLOCKED`, `STAGE_RUNNING`,
`APPROVAL_REQUIRED`, `PERMISSION_DENIED`, `TOOL_NOT_INSTALLED`, `FILE_NOT_FOUND`,
`INVALID_ARGUMENT`, `INTERNAL_ERROR`.

Guarantees:
- Stable UUID IDs (`project_id`, `run_id`, `entity_id`)
- Incremental retrieval via `since_event_id` cursor returning `next_event_id`
- Idempotent `run_stage` keyed by content fingerprint
- Approval required for action tools (`run_stage`, `cancel_stage`), scoped to session only
- Session expiry clears approvals on disconnect/reconnect

## 3. CLI (`eelab`)

Delegates over IPC when daemon is running; boots daemon inline when absent.
Commands: `run`, `run-all`, `status`, `watch`, `add`, `list`, `params`, `workspace`,
`snapshot`, `report`, `lease`, `release`, `daemon`, `mcp`, `github`, `db init`, `calc`.

## 4. Security Honesty (C10)

Python audit hooks (`src/eelab/adapters/capability.py`) are **deterrence**, not a
sandbox. Same-user processes are **not** contained and **not** authenticated by audit
hooks or the named-pipe DACL. The audit log provides accountability, not tamper-proof
evidence.
