import sqlite3
from pathlib import Path

import pytest

from eelab.daemon.state.db import DaemonDB
from eelab.daemon.state.schema import REQUIRED_TABLES


def test_schema_creates_all_required_tables(tmp_path: Path) -> None:
    db = DaemonDB(tmp_path / "daemon.db")
    try:
        tables = db.list_tables()
        for table in REQUIRED_TABLES:
            assert table in tables, f"missing table: {table}"
    finally:
        db.close()


def test_fts5_entity_search(tmp_path: Path) -> None:
    db = DaemonDB(tmp_path / "daemon.db")
    try:
        db.upsert_project("p1", "Demo", tmp_path)
        db.upsert_entity("p1", "component", "R101", "10k pullup resistor")
        hits = db.search_entities("pullup")
        assert len(hits) == 1
        assert hits[0]["name"] == "R101"
    finally:
        db.close()


def test_atomic_generation_commit(tmp_path: Path) -> None:
    db = DaemonDB(tmp_path / "daemon.db")
    try:
        db.upsert_project("p1", "Demo", tmp_path)
        db.upsert_stage("p1", "erc", auto=True)
        run_id = db.start_run("p1", "erc", "cfp", "eid")
        gen1 = db.commit_generation("p1", "erc", run_id, "cfp", "eid", "ofp1", True)
        gen2 = db.commit_generation("p1", "erc", run_id, "cfp", "eid", "ofp2", True)
        assert gen2 == gen1 + 1
        latest = db.get_latest_generation("p1", "erc")
        assert latest is not None
        assert latest["generation"] == gen2
        assert latest["output_fingerprint"] == "ofp2"
    finally:
        db.close()


def test_audit_log_is_append_only(tmp_path: Path) -> None:
    db = DaemonDB(tmp_path / "daemon.db")
    try:
        row_id = db.append_audit("COMMAND_ACCEPTED", "ping", {"seq": 1})
        assert row_id >= 1
        with pytest.raises(sqlite3.IntegrityError):
            db.execute_raw("UPDATE audit_log SET event_type = 'TAMPERED' WHERE id = ?", (row_id,))
        with pytest.raises(sqlite3.IntegrityError):
            db.execute_raw("DELETE FROM audit_log WHERE id = ?", (row_id,))
    finally:
        db.close()


def test_port_lease_and_release(tmp_path: Path) -> None:
    db = DaemonDB(tmp_path / "daemon.db")
    try:
        db.upsert_project("p1", "Demo", tmp_path)
        assert db.lease_generation("p1", "erc", 1, "holder-a", 60.0)
        assert not db.lease_generation("p1", "erc", 1, "holder-b", 60.0)
        assert db.release_lease("p1", "erc", 1, "holder-a")
        assert db.lease_generation("p1", "erc", 1, "holder-b", 60.0)
    finally:
        db.close()
