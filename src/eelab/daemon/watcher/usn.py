"""USN journal checkpoint storage and catch-up contract."""

from __future__ import annotations

from eelab.daemon.state.db import DaemonDB


class USNCheckpointStore:
    """Persists NTFS USN journal checkpoints in daemon.db."""

    def __init__(self, db: DaemonDB) -> None:
        self._db = db

    def get(self, volume_id: str) -> tuple[int, int] | None:
        return self._db.get_usn_checkpoint(volume_id)

    def save(self, volume_id: str, journal_id: int, next_usn: int) -> None:
        self._db.upsert_usn_checkpoint(volume_id, journal_id, next_usn)
