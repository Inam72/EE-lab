"""Read-only daemon.db reader for last-known badges when the daemon is dead.

Aligned to Bit 1's daemon.db `stage_status` schema:
  (project_id, stage_name, state, stale, last_run_id, last_generation,
   content_fingerprint, execution_identity, output_fingerprint,
   deterministic_badge, updated_at)

Safety rule: when the daemon is offline, never report a false-positive "fresh"
or "pass" badge because inputs may have changed while the daemon was not running.
"""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from eelab.launcher.contracts import BadgeState, BadgeUpdate

logger = logging.getLogger(__name__)

BadgeSource = Literal["daemon_db_readonly", "absent"]

_VALID_OFFLINE_STATES: frozenset[str] = frozenset({"stale", "failed", "never", "unknown"})


@dataclass(frozen=True, slots=True)
class DaemonBadgeSnapshot:
    source: BadgeSource
    badges: dict[tuple[str, str], BadgeUpdate]


def read_daemon_badges(daemon_db_path: Path) -> DaemonBadgeSnapshot:
    """Read last-known stage statuses from daemon.db strictly read-only.

    If daemon.db does not exist, returns an empty snapshot with source="absent".
    Any database corruption or query error is logged and re-raised explicitly.
    """
    if not daemon_db_path.exists():
        return DaemonBadgeSnapshot(source="absent", badges={})

    uri = f"file:{daemon_db_path.as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    try:
        rows = conn.execute(
            "SELECT project_id, stage_name, state, stale, deterministic_badge, updated_at "
            "FROM stage_status"
        ).fetchall()
    except sqlite3.DatabaseError as exc:
        logger.warning("Failed reading daemon.db read-only at %s: %s", daemon_db_path, exc)
        raise
    finally:
        conn.close()

    badges: dict[tuple[str, str], BadgeUpdate] = {}
    for project_id, stage_name, raw_state, raw_stale, raw_det, raw_updated in rows:
        pid = str(project_id)
        sname = str(stage_name)
        state_str = str(raw_state).lower()
        is_stale = bool(raw_stale)
        det_str = str(raw_det) if raw_det is not None else "unknown"
        updated_str = str(raw_updated) if raw_updated is not None else ""
        meta = f"updated {updated_str}" if updated_str else f"badge={det_str}"

        if is_stale:
            state: BadgeState = "stale"
            detail = f"Last known: stale ({meta}, daemon offline)"
        elif state_str in {"fresh", "pass", "passed", "succeeded", "complete"}:
            state = "unknown"
            detail = f"Last known: {state_str} ({meta}, daemon offline — unverified)"
        elif state_str in _VALID_OFFLINE_STATES:
            state = state_str  # type: ignore[assignment]  # validated against _VALID_OFFLINE_STATES
            detail = f"{state_str} ({meta}, daemon offline)"
        else:
            state = "unknown"
            detail = f"Unknown stored state '{state_str}' ({meta}, daemon offline)"

        badges[(pid, sname)] = BadgeUpdate(
            project_id=pid,
            stage_name=sname,
            state=state,
            detail=detail,
        )

    return DaemonBadgeSnapshot(source="daemon_db_readonly", badges=badges)
