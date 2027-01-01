"""daemon.db SQLite schema and migrations (PROTECTED).

Includes all required tables plus FTS5 entity index and append-only triggers
on audit_log. Note per C10: the audit log provides accountability, not
tamper-proof evidence against a privileged local user.
"""

from __future__ import annotations

import sqlite3

SCHEMA_VERSION = 1

REQUIRED_TABLES: tuple[str, ...] = (
    "projects",
    "stages",
    "runs",
    "stage_status",
    "stage_generations",
    "file_hashes",
    "watches",
    "usn_checkpoints",
    "entities",
    "entities_fts",
    "workspaces",
    "hardware",
    "lifecycle_profiles",
    "audit_log",
    "mcp_sessions",
    "generation_leases",
    "trusted_projects",
)

AUDIT_EVENT_TYPES: frozenset[str] = frozenset(
    {
        "DAEMON_STARTED",
        "DAEMON_STOPPED",
        "COMMAND_ACCEPTED",
        "COMMAND_REJECTED",
        "MALFORMED_MESSAGE",
        "STAGE_STARTED",
        "STAGE_SUCCEEDED",
        "STAGE_FAILED",
        "STAGE_CANCELLED",
        "STAGE_CRASHED",
        "STAGE_STALE",
        "GENERATION_COMMITTED",
        "PORT_LEASED",
        "PORT_RELEASED",
        "RECONCILIATION_RUN",
        "WATCH_OVERFLOW",
        "MCP_TOOL_CALLED",
        "MCP_APPROVAL_GRANTED",
        "MCP_APPROVAL_DENIED",
    }
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS schema_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    project_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    root_path TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stages (
    project_id TEXT NOT NULL,
    stage_name TEXT NOT NULL,
    depends_on_json TEXT NOT NULL DEFAULT '[]',
    auto INTEGER NOT NULL DEFAULT 1,
    tool_name TEXT NOT NULL DEFAULT 'builtin',
    params_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (project_id, stage_name),
    FOREIGN KEY (project_id) REFERENCES projects(project_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL,
    stage_name TEXT NOT NULL,
    state TEXT NOT NULL,
    content_fingerprint TEXT NOT NULL,
    execution_identity TEXT NOT NULL,
    output_fingerprint TEXT,
    deterministic INTEGER NOT NULL DEFAULT 1,
    exit_code INTEGER,
    staging_dir TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    error_message TEXT,
    FOREIGN KEY (project_id, stage_name) REFERENCES stages(project_id, stage_name) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS stage_status (
    project_id TEXT NOT NULL,
    stage_name TEXT NOT NULL,
    state TEXT NOT NULL,
    stale INTEGER NOT NULL DEFAULT 0,
    last_run_id INTEGER,
    last_generation INTEGER,
    content_fingerprint TEXT,
    execution_identity TEXT,
    output_fingerprint TEXT,
    deterministic_badge TEXT NOT NULL DEFAULT 'unknown',
    updated_at TEXT NOT NULL,
    PRIMARY KEY (project_id, stage_name),
    FOREIGN KEY (project_id, stage_name) REFERENCES stages(project_id, stage_name) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS stage_generations (
    project_id TEXT NOT NULL,
    stage_name TEXT NOT NULL,
    generation INTEGER NOT NULL,
    run_id INTEGER NOT NULL,
    content_fingerprint TEXT NOT NULL,
    execution_identity TEXT NOT NULL,
    output_fingerprint TEXT NOT NULL,
    deterministic INTEGER NOT NULL,
    committed_at TEXT NOT NULL,
    PRIMARY KEY (project_id, stage_name, generation),
    FOREIGN KEY (project_id, stage_name) REFERENCES stages(project_id, stage_name) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS file_hashes (
    project_id TEXT NOT NULL,
    rel_path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (project_id, rel_path),
    FOREIGN KEY (project_id) REFERENCES projects(project_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS watches (
    watch_id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL,
    path TEXT NOT NULL,
    recursive INTEGER NOT NULL DEFAULT 1,
    active INTEGER NOT NULL DEFAULT 1,
    UNIQUE (project_id, path),
    FOREIGN KEY (project_id) REFERENCES projects(project_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS usn_checkpoints (
    volume_id TEXT PRIMARY KEY,
    journal_id INTEGER NOT NULL,
    next_usn INTEGER NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS entities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    attributes_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE (project_id, entity_type, name),
    FOREIGN KEY (project_id) REFERENCES projects(project_id) ON DELETE CASCADE
);

CREATE VIRTUAL TABLE IF NOT EXISTS entities_fts USING fts5(
    name,
    description,
    entity_type,
    content='entities',
    content_rowid='id'
);

CREATE TRIGGER IF NOT EXISTS entities_ai AFTER INSERT ON entities BEGIN
    INSERT INTO entities_fts(rowid, name, description, entity_type)
    VALUES (new.id, new.name, new.description, new.entity_type);
END;

CREATE TRIGGER IF NOT EXISTS entities_ad AFTER DELETE ON entities BEGIN
    INSERT INTO entities_fts(entities_fts, rowid, name, description, entity_type)
    VALUES ('delete', old.id, old.name, old.description, old.entity_type);
END;

CREATE TRIGGER IF NOT EXISTS entities_au AFTER UPDATE ON entities BEGIN
    INSERT INTO entities_fts(entities_fts, rowid, name, description, entity_type)
    VALUES ('delete', old.id, old.name, old.description, old.entity_type);
    INSERT INTO entities_fts(rowid, name, description, entity_type)
    VALUES (new.id, new.name, new.description, new.entity_type);
END;

CREATE TABLE IF NOT EXISTS workspaces (
    workspace_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    config_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS hardware (
    device_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    port TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS lifecycle_profiles (
    tool_name TEXT PRIMARY KEY,
    executable_hint TEXT,
    window_title_pattern TEXT,
    graceful_timeout_s REAL NOT NULL DEFAULT 5.0,
    config_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    event_type TEXT NOT NULL,
    actor TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TRIGGER IF NOT EXISTS audit_log_no_update
BEFORE UPDATE ON audit_log
BEGIN
    SELECT RAISE(ABORT, 'audit_log is append-only');
END;

CREATE TRIGGER IF NOT EXISTS audit_log_no_delete
BEFORE DELETE ON audit_log
BEGIN
    SELECT RAISE(ABORT, 'audit_log is append-only');
END;

CREATE TABLE IF NOT EXISTS mcp_sessions (
    session_id TEXT PRIMARY KEY,
    client_name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS generation_leases (
    project_id TEXT NOT NULL,
    stage_name TEXT NOT NULL,
    generation INTEGER NOT NULL,
    holder_id TEXT NOT NULL,
    expires_at_epoch REAL NOT NULL,
    PRIMARY KEY (project_id, stage_name, generation)
);

CREATE TABLE IF NOT EXISTS trusted_projects (
    project_id TEXT PRIMARY KEY,
    root_path TEXT NOT NULL,
    trusted_at TEXT NOT NULL,
    trusted_by TEXT NOT NULL
);
"""


def migrate(conn: sqlite3.Connection) -> None:
    """Create or migrate daemon.db schema idempotently."""
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.executescript(SCHEMA_SQL)
    conn.execute(
        "INSERT OR REPLACE INTO schema_meta(key, value) VALUES ('version', ?)",
        (str(SCHEMA_VERSION),),
    )
    conn.commit()
