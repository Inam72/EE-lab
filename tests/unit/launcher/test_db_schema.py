"""Unit tests for launcher.db schema, repository, and read-only daemon.db reader."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from eelab.launcher.db.daemon_reader import read_daemon_badges
from eelab.launcher.db.repository import LauncherRepository
from eelab.launcher.db.schema import REQUIRED_TABLES, init_launcher_db

EXPECTED_TABLES = {
    "tools",
    "recents",
    "pinned",
    "templates",
    "file_associations",
    "ui_prefs",
    "trusted_projects",
}


def test_required_tables_match_contract() -> None:
    assert set(REQUIRED_TABLES) == EXPECTED_TABLES


def test_init_launcher_db_creates_all_tables(tmp_path: Path) -> None:
    db_path = tmp_path / "launcher.db"
    conn = init_launcher_db(db_path)
    try:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
        table_names = {row[0] for row in rows}
        assert EXPECTED_TABLES.issubset(table_names)
    finally:
        conn.close()


def test_repository_crud_roundtrip(tmp_path: Path) -> None:
    repo = LauncherRepository(tmp_path / "launcher.db")
    try:
        repo.upsert_tool(
            tool_id="kicad",
            name="KiCad",
            executable="/usr/bin/kicad",
            is_pipeline_tool=True,
            installed=True,
            default_args=["--project"],
        )
        tools = repo.list_tools()
        assert len(tools) == 1
        assert tools[0].tool_id == "kicad"
        assert tools[0].is_pipeline_tool is True

        repo.record_recent(tool_id="kicad", file_path="/tmp/amp.kicad_pro", label="Amp Board")
        recents = repo.list_recents()
        assert len(recents) == 1
        assert recents[0].file_path == "/tmp/amp.kicad_pro"

        repo.pin_item(item_id="pin-kicad", tool_id="kicad", file_path="/tmp/amp.kicad_pro", label="Amp")
        assert len(repo.list_pinned()) == 1
        repo.unpin_item("pin-kicad")
        assert repo.list_pinned() == []

        repo.add_template(
            template_id="tpl-2layer",
            tool_id="kicad",
            name="2-Layer PCB",
            template_path="/tmp/tpl/2layer",
        )
        assert len(repo.list_templates()) == 1

        repo.set_file_association(".kicad_pro", "kicad")
        assert repo.get_tool_for_extension(".kicad_pro") == "kicad"

        repo.set_pref("theme", "dark")
        assert repo.get_pref("theme") == "dark"
        assert repo.get_pref("missing", "fallback") == "fallback"

        repo.trust_project("proj-1", "/tmp/proj1")
        assert repo.is_project_trusted("proj-1") is True
        repo.untrust_project("proj-1")
        assert repo.is_project_trusted("proj-1") is False

        repo.remove_recent(recents[0].recent_id)
        assert repo.list_recents() == []
    finally:
        repo.close()


def test_daemon_reader_missing_db_returns_unknown_empty(tmp_path: Path) -> None:
    snapshot = read_daemon_badges(tmp_path / "does_not_exist.db")
    assert snapshot.source == "absent"
    assert snapshot.badges == {}


def test_daemon_reader_never_returns_false_positive_fresh_when_daemon_dead(tmp_path: Path) -> None:
    daemon_db = tmp_path / "daemon.db"
    conn = sqlite3.connect(daemon_db)
    conn.execute(
        """
        CREATE TABLE stage_status (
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
            PRIMARY KEY (project_id, stage_name)
        )
        """
    )
    conn.execute(
        "INSERT INTO stage_status (project_id, stage_name, state, stale, deterministic_badge, updated_at) "
        "VALUES ('proj-1', 'erc', 'fresh', 0, 'pass', '2027-01-01T10:00:00Z')"
    )
    conn.execute(
        "INSERT INTO stage_status (project_id, stage_name, state, stale, deterministic_badge, updated_at) "
        "VALUES ('proj-1', 'drc', 'failed', 0, 'fail', '2027-01-01T10:01:00Z')"
    )
    conn.execute(
        "INSERT INTO stage_status (project_id, stage_name, state, stale, deterministic_badge, updated_at) "
        "VALUES ('proj-1', 'spice', 'passed', 1, 'pass', '2027-01-01T10:02:00Z')"
    )
    conn.commit()
    conn.close()

    snapshot = read_daemon_badges(daemon_db)
    assert snapshot.source == "daemon_db_readonly"
    erc = snapshot.badges[("proj-1", "erc")]
    assert erc.state == "unknown"
    assert "daemon offline" in erc.detail.lower()
    drc = snapshot.badges[("proj-1", "drc")]
    assert drc.state == "failed"
    spice = snapshot.badges[("proj-1", "spice")]
    assert spice.state == "stale"


def test_daemon_reader_corrupt_db_raises_explicit_error(tmp_path: Path) -> None:
    bad_db = tmp_path / "daemon.db"
    bad_db.write_bytes(b"not a sqlite database")
    with pytest.raises(sqlite3.DatabaseError):
        read_daemon_badges(bad_db)
