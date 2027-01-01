"""Protected schema definition for launcher.db (owned by Bit 2).

The daemon does not write to launcher.db. All launcher state lives here.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA_VERSION = 1

REQUIRED_TABLES: tuple[str, ...] = (
    "tools",
    "recents",
    "pinned",
    "templates",
    "file_associations",
    "ui_prefs",
    "trusted_projects",
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS tools (
    tool_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    executable TEXT NOT NULL,
    is_pipeline_tool INTEGER NOT NULL DEFAULT 0 CHECK (is_pipeline_tool IN (0, 1)),
    installed INTEGER NOT NULL DEFAULT 1 CHECK (installed IN (0, 1)),
    default_args_json TEXT NOT NULL DEFAULT '[]',
    install_hint TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS recents (
    recent_id INTEGER PRIMARY KEY AUTOINCREMENT,
    tool_id TEXT NOT NULL REFERENCES tools(tool_id) ON DELETE CASCADE,
    file_path TEXT NOT NULL,
    label TEXT NOT NULL,
    last_opened_at TEXT NOT NULL,
    UNIQUE(tool_id, file_path)
);

CREATE TABLE IF NOT EXISTS pinned (
    item_id TEXT PRIMARY KEY,
    tool_id TEXT NOT NULL REFERENCES tools(tool_id) ON DELETE CASCADE,
    file_path TEXT,
    label TEXT NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0,
    pinned_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS templates (
    template_id TEXT PRIMARY KEY,
    tool_id TEXT NOT NULL REFERENCES tools(tool_id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    template_path TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS file_associations (
    extension TEXT PRIMARY KEY,
    tool_id TEXT NOT NULL REFERENCES tools(tool_id) ON DELETE CASCADE,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ui_prefs (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS trusted_projects (
    project_id TEXT PRIMARY KEY,
    project_path TEXT NOT NULL,
    trusted_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_recents_last_opened ON recents(last_opened_at DESC);
CREATE INDEX IF NOT EXISTS idx_pinned_sort ON pinned(sort_order ASC, pinned_at DESC);
"""


def default_launcher_db_path() -> Path:
    """Return the default per-user launcher.db path without hardcoding a drive."""
    return Path.home() / "ee-lab" / "launcher.db"


def init_launcher_db(db_path: Path) -> sqlite3.Connection:
    """Open launcher.db, enable WAL + foreign keys, and apply the schema."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 3000")
    conn.executescript(SCHEMA_SQL)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    conn.commit()
    return conn
