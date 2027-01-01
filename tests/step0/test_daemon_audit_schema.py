from pathlib import Path

import pytest

from eelab.daemon.state.db import DaemonDB
from eelab.daemon.state.schema import AUDIT_EVENT_TYPES


def test_step0_audit_event_types_enforced(tmp_path: Path) -> None:
    db = DaemonDB(tmp_path / "daemon.db")
    try:
        for ev in AUDIT_EVENT_TYPES:
            db.append_audit(ev, "test", {"ok": True})
        assert len(db.get_audit_log()) == len(AUDIT_EVENT_TYPES)
        with pytest.raises(ValueError):
            db.append_audit("UNKNOWN_EVENT", "test", {})
    finally:
        db.close()
