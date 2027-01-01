from pathlib import Path

from eelab.daemon.state.db import DaemonDB
from eelab.daemon.watcher.watcher import FileReconciler


def test_step0_watch_overflow_triggers_reconciliation(tmp_path: Path) -> None:
    proj = tmp_path / "proj"
    proj.mkdir()
    f = proj / "design.kicad_sch"
    f.write_text("initial", encoding="utf-8")

    db = DaemonDB(tmp_path / "daemon.db")
    try:
        db.upsert_project("p1", "Demo", proj)
        rec = FileReconciler(db)
        rec.reconcile("p1", proj)
        f.write_text("changed-during-overflow", encoding="utf-8")

        result = rec.handle_overflow("p1", proj, bytes_read=0)
        assert result is not None
        assert "design.kicad_sch" in result.modified

        events = [e["event_type"] for e in db.get_audit_log()]
        assert "WATCH_OVERFLOW" in events
        assert "RECONCILIATION_RUN" in events
    finally:
        db.close()
