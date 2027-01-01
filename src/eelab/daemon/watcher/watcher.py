"""File hash reconciliation and watch-overflow handling."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from eelab.daemon.state.db import DaemonDB
from eelab.shared.fingerprint import hash_file

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ReconciliationDiff:
    """Differences detected between disk state and daemon.db file_hashes."""

    added: tuple[str, ...]
    modified: tuple[str, ...]
    removed: tuple[str, ...]

    @property
    def has_changes(self) -> bool:
        return bool(self.added or self.modified or self.removed)


class FileReconciler:
    """Reconciles project directory contents against stored SHA-256 hashes."""

    def __init__(self, db: DaemonDB) -> None:
        self._db = db

    def reconcile(self, project_id: str, root: Path) -> ReconciliationDiff:
        """Walk project root, update file_hashes, and return detected diff."""
        previous = self._db.get_file_hashes(project_id)
        current_paths: dict[str, Path] = {}
        if root.exists():
            for path in sorted(root.rglob("*")):
                if path.is_file():
                    rel = path.relative_to(root).as_posix()
                    current_paths[rel] = path

        added: list[str] = []
        modified: list[str] = []
        removed: list[str] = sorted(set(previous.keys()) - set(current_paths.keys()))

        for rel, path in current_paths.items():
            stat = path.stat()
            digest = hash_file(path)
            if rel not in previous:
                added.append(rel)
            elif previous[rel] != digest:
                modified.append(rel)
            self._db.upsert_file_hash(
                project_id=project_id,
                rel_path=rel,
                sha256=digest,
                size_bytes=stat.st_size,
                mtime_ns=stat.st_mtime_ns,
            )

        diff = ReconciliationDiff(
            added=tuple(sorted(added)),
            modified=tuple(sorted(modified)),
            removed=tuple(removed),
        )
        self._db.append_audit(
            "RECONCILIATION_RUN",
            "watcher",
            {
                "project_id": project_id,
                "added": len(diff.added),
                "modified": len(diff.modified),
                "removed": len(diff.removed),
            },
        )
        return diff

    def handle_overflow(
        self, project_id: str, root: Path, bytes_read: int
    ) -> ReconciliationDiff | None:
        """When ReadDirectoryChangesW returns bytesRead == 0, run full reconciliation."""
        if bytes_read != 0:
            return None
        log.warning("Watch buffer overflow (bytesRead == 0) for %s; reconciling", project_id)
        self._db.append_audit("WATCH_OVERFLOW", "watcher", {"project_id": project_id})
        return self.reconcile(project_id, root)
