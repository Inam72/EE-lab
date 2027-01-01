from pathlib import Path

from eelab.daemon.state.db import DaemonDB
from eelab.daemon.watcher.usn import USNCheckpointStore
from eelab.daemon.watcher.watcher import FileReconciler


def test_reconciler_detects_modified_and_new_files(tmp_path: Path) -> None:
    proj = tmp_path / "proj"
    proj.mkdir()
    sch = proj / "board.kicad_sch"
    sch.write_text("v1", encoding="utf-8")

    db = DaemonDB(tmp_path / "daemon.db")
    try:
        db.upsert_project("p1", "Board", proj)
        rec = FileReconciler(db)
        first = rec.reconcile("p1", proj)
        assert "board.kicad_sch" in first.added
        assert not first.modified

        # Modify while daemon is "stopped"
        sch.write_text("v2", encoding="utf-8")
        second = rec.reconcile("p1", proj)
        assert "board.kicad_sch" in second.modified
    finally:
        db.close()


def test_usn_checkpoint_roundtrip(tmp_path: Path) -> None:
    db = DaemonDB(tmp_path / "daemon.db")
    try:
        store = USNCheckpointStore(db)
        assert store.get("C:") is None
        store.save("C:", journal_id=42, next_usn=1000)
        assert store.get("C:") == (42, 1000)
    finally:
        db.close()
