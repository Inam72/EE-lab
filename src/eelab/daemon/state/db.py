"""Thread-safe daemon.db access layer."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

from eelab.daemon.state.schema import AUDIT_EVENT_TYPES, migrate


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class DaemonDB:
    """Owns the daemon.db SQLite connection and atomic state transitions."""

    def __init__(self, db_path: Path) -> None:
        self._path = db_path
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        migrate(self._conn)

    @property
    def path(self) -> Path:
        return self._path

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def list_tables(self) -> set[str]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT name FROM sqlite_master WHERE type IN ('table', 'view')"
            ).fetchall()
            return {str(row["name"]) for row in rows}

    def execute_raw(self, sql: str, params: Sequence[object] = ()) -> sqlite3.Cursor:
        """Execute a raw SQL statement inside the DB lock (used by tests/internal ops)."""
        with self._lock:
            cur = self._conn.execute(sql, tuple(params))
            self._conn.commit()
            return cur

    def upsert_project(self, project_id: str, name: str, root_path: Path) -> None:
        now = _utc_now()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO projects(project_id, name, root_path, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(project_id) DO UPDATE SET
                    name = excluded.name,
                    root_path = excluded.root_path,
                    updated_at = excluded.updated_at
                """,
                (project_id, name, str(root_path), now, now),
            )
            self._conn.commit()

    def upsert_stage(
        self,
        project_id: str,
        stage_name: str,
        depends_on: Sequence[str] = (),
        auto: bool = True,
        tool_name: str = "builtin",
        params: Mapping[str, object] | None = None,
    ) -> None:
        now = _utc_now()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO stages(
                    project_id, stage_name, depends_on_json, auto, tool_name, params_json
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(project_id, stage_name) DO UPDATE SET
                    depends_on_json = excluded.depends_on_json,
                    auto = excluded.auto,
                    tool_name = excluded.tool_name,
                    params_json = excluded.params_json
                """,
                (
                    project_id,
                    stage_name,
                    json.dumps(list(depends_on)),
                    1 if auto else 0,
                    tool_name,
                    json.dumps(dict(params or {}), sort_keys=True),
                ),
            )
            self._conn.execute(
                """
                INSERT OR IGNORE INTO stage_status(
                    project_id, stage_name, state, stale, updated_at
                ) VALUES (?, ?, 'IDLE', 0, ?)
                """,
                (project_id, stage_name, now),
            )
            self._conn.commit()

    def list_stages(self, project_id: str) -> list[dict[str, object]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT s.project_id, s.stage_name, s.depends_on_json, s.auto,
                       s.tool_name, s.params_json, st.state, st.stale,
                       st.last_generation, st.content_fingerprint,
                       st.execution_identity, st.output_fingerprint,
                       st.deterministic_badge
                FROM stages s
                LEFT JOIN stage_status st
                  ON s.project_id = st.project_id AND s.stage_name = st.stage_name
                WHERE s.project_id = ?
                ORDER BY s.stage_name
                """,
                (project_id,),
            ).fetchall()
            result: list[dict[str, object]] = []
            for row in rows:
                result.append(
                    {
                        "project_id": str(row["project_id"]),
                        "stage_name": str(row["stage_name"]),
                        "depends_on": json.loads(str(row["depends_on_json"])),
                        "auto": bool(row["auto"]),
                        "tool_name": str(row["tool_name"]),
                        "params": json.loads(str(row["params_json"])),
                        "state": str(row["state"]) if row["state"] is not None else "IDLE",
                        "stale": bool(row["stale"]) if row["stale"] is not None else False,
                        "last_generation": row["last_generation"],
                        "content_fingerprint": row["content_fingerprint"],
                        "execution_identity": row["execution_identity"],
                        "output_fingerprint": row["output_fingerprint"],
                        "deterministic_badge": str(row["deterministic_badge"] or "unknown"),
                    }
                )
            return result

    def start_run(
        self,
        project_id: str,
        stage_name: str,
        content_fingerprint: str,
        execution_identity: str,
        staging_dir: Path | None = None,
    ) -> int:
        now = _utc_now()
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO runs(
                    project_id, stage_name, state, content_fingerprint,
                    execution_identity, staging_dir, started_at
                ) VALUES (?, ?, 'RUNNING', ?, ?, ?, ?)
                """,
                (
                    project_id,
                    stage_name,
                    content_fingerprint,
                    execution_identity,
                    str(staging_dir) if staging_dir is not None else None,
                    now,
                ),
            )
            run_id = int(cur.lastrowid or 0)
            self._conn.execute(
                """
                UPDATE stage_status
                SET state = 'RUNNING', last_run_id = ?, content_fingerprint = ?,
                    execution_identity = ?, updated_at = ?
                WHERE project_id = ? AND stage_name = ?
                """,
                (run_id, content_fingerprint, execution_identity, now, project_id, stage_name),
            )
            self._conn.commit()
            return run_id

    def request_run_cancel(self, run_id: int, project_id: str, stage_name: str) -> bool:
        """Mark the active run and its stage status as cancellation-requested."""
        now = _utc_now()
        with self._lock:
            cur = self._conn.execute(
                """
                UPDATE runs
                SET state = 'CANCELLED_REQUESTED'
                WHERE run_id = ? AND project_id = ? AND stage_name = ? AND state = 'RUNNING'
                """,
                (run_id, project_id, stage_name),
            )
            if cur.rowcount != 1:
                return False
            self._conn.execute(
                """
                UPDATE stage_status
                SET state = 'CANCELLED_REQUESTED', updated_at = ?
                WHERE project_id = ? AND stage_name = ? AND last_run_id = ?
                """,
                (now, project_id, stage_name, run_id),
            )
            self._conn.commit()
            return True

    def finish_run(
        self,
        run_id: int,
        project_id: str,
        stage_name: str,
        state: str,
        exit_code: int | None = None,
        output_fingerprint: str | None = None,
        deterministic: bool = True,
        error_message: str | None = None,
    ) -> None:
        now = _utc_now()
        badge = "deterministic" if deterministic else "nondeterministic"
        with self._lock:
            self._conn.execute(
                """
                UPDATE runs
                SET state = ?, exit_code = ?, output_fingerprint = ?,
                    deterministic = ?, finished_at = ?, error_message = ?
                WHERE run_id = ?
                """,
                (
                    state,
                    exit_code,
                    output_fingerprint,
                    1 if deterministic else 0,
                    now,
                    error_message,
                    run_id,
                ),
            )
            self._conn.execute(
                """
                UPDATE stage_status
                SET state = ?, output_fingerprint = COALESCE(?, output_fingerprint),
                    deterministic_badge = ?, updated_at = ?
                WHERE project_id = ? AND stage_name = ?
                """,
                (state, output_fingerprint, badge, now, project_id, stage_name),
            )
            self._conn.commit()

    def commit_generation(
        self,
        project_id: str,
        stage_name: str,
        run_id: int,
        content_fingerprint: str,
        execution_identity: str,
        output_fingerprint: str,
        deterministic: bool,
    ) -> int:
        """Atomically allocate and commit the next stage generation."""
        now = _utc_now()
        badge = "deterministic" if deterministic else "nondeterministic"
        with self._lock:
            row = self._conn.execute(
                """
                SELECT COALESCE(MAX(generation), 0) AS max_gen
                FROM stage_generations
                WHERE project_id = ? AND stage_name = ?
                """,
                (project_id, stage_name),
            ).fetchone()
            next_gen = int(row["max_gen"]) + 1 if row is not None else 1
            self._conn.execute(
                """
                INSERT INTO stage_generations(
                    project_id, stage_name, generation, run_id,
                    content_fingerprint, execution_identity, output_fingerprint,
                    deterministic, committed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project_id,
                    stage_name,
                    next_gen,
                    run_id,
                    content_fingerprint,
                    execution_identity,
                    output_fingerprint,
                    1 if deterministic else 0,
                    now,
                ),
            )
            self._conn.execute(
                """
                UPDATE stage_status
                SET state = 'SUCCEEDED', stale = 0, last_run_id = ?,
                    last_generation = ?, content_fingerprint = ?,
                    execution_identity = ?, output_fingerprint = ?,
                    deterministic_badge = ?, updated_at = ?
                WHERE project_id = ? AND stage_name = ?
                """,
                (
                    run_id,
                    next_gen,
                    content_fingerprint,
                    execution_identity,
                    output_fingerprint,
                    badge,
                    now,
                    project_id,
                    stage_name,
                ),
            )
            self._conn.execute(
                """
                UPDATE runs
                SET state = 'SUCCEEDED', output_fingerprint = ?,
                    deterministic = ?, finished_at = ?
                WHERE run_id = ?
                """,
                (output_fingerprint, 1 if deterministic else 0, now, run_id),
            )
            self._conn.commit()
            return next_gen

    def get_latest_generation(
        self, project_id: str, stage_name: str
    ) -> dict[str, object] | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT project_id, stage_name, generation, run_id,
                       content_fingerprint, execution_identity,
                       output_fingerprint, deterministic, committed_at
                FROM stage_generations
                WHERE project_id = ? AND stage_name = ?
                ORDER BY generation DESC
                LIMIT 1
                """,
                (project_id, stage_name),
            ).fetchone()
            if row is None:
                return None
            return {
                "project_id": str(row["project_id"]),
                "stage_name": str(row["stage_name"]),
                "generation": int(row["generation"]),
                "run_id": int(row["run_id"]),
                "content_fingerprint": str(row["content_fingerprint"]),
                "execution_identity": str(row["execution_identity"]),
                "output_fingerprint": str(row["output_fingerprint"]),
                "deterministic": bool(row["deterministic"]),
                "committed_at": str(row["committed_at"]),
            }

    def mark_stage_stale(self, project_id: str, stage_name: str) -> None:
        now = _utc_now()
        with self._lock:
            self._conn.execute(
                """
                UPDATE stage_status
                SET stale = 1, updated_at = ?
                WHERE project_id = ? AND stage_name = ?
                """,
                (now, project_id, stage_name),
            )
            self._conn.commit()

    def get_incomplete_runs(self) -> list[dict[str, object]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT run_id, project_id, stage_name, state, staging_dir
                FROM runs
                WHERE state IN ('RUNNING', 'CANCELLED_REQUESTED')
                """
            ).fetchall()
            return [
                {
                    "run_id": int(r["run_id"]),
                    "project_id": str(r["project_id"]),
                    "stage_name": str(r["stage_name"]),
                    "state": str(r["state"]),
                    "staging_dir": str(r["staging_dir"]) if r["staging_dir"] is not None else None,
                }
                for r in rows
            ]

    def upsert_file_hash(
        self, project_id: str, rel_path: str, sha256: str, size_bytes: int, mtime_ns: int
    ) -> None:
        now = _utc_now()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO file_hashes(
                    project_id, rel_path, sha256, size_bytes, mtime_ns, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(project_id, rel_path) DO UPDATE SET
                    sha256 = excluded.sha256,
                    size_bytes = excluded.size_bytes,
                    mtime_ns = excluded.mtime_ns,
                    updated_at = excluded.updated_at
                """,
                (project_id, rel_path, sha256, size_bytes, mtime_ns, now),
            )
            self._conn.commit()

    def get_file_hashes(self, project_id: str) -> dict[str, str]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT rel_path, sha256 FROM file_hashes WHERE project_id = ?",
                (project_id,),
            ).fetchall()
            return {str(r["rel_path"]): str(r["sha256"]) for r in rows}

    def upsert_usn_checkpoint(self, volume_id: str, journal_id: int, next_usn: int) -> None:
        now = _utc_now()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO usn_checkpoints(volume_id, journal_id, next_usn, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(volume_id) DO UPDATE SET
                    journal_id = excluded.journal_id,
                    next_usn = excluded.next_usn,
                    updated_at = excluded.updated_at
                """,
                (volume_id, journal_id, next_usn, now),
            )
            self._conn.commit()

    def get_usn_checkpoint(self, volume_id: str) -> tuple[int, int] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT journal_id, next_usn FROM usn_checkpoints WHERE volume_id = ?",
                (volume_id,),
            ).fetchone()
            if row is None:
                return None
            return (int(row["journal_id"]), int(row["next_usn"]))

    def upsert_entity(
        self,
        project_id: str,
        entity_type: str,
        name: str,
        description: str = "",
        attributes: Mapping[str, object] | None = None,
    ) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO entities(project_id, entity_type, name, description, attributes_json)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(project_id, entity_type, name) DO UPDATE SET
                    description = excluded.description,
                    attributes_json = excluded.attributes_json
                """,
                (
                    project_id,
                    entity_type,
                    name,
                    description,
                    json.dumps(dict(attributes or {}), sort_keys=True),
                ),
            )
            self._conn.commit()

    def search_entities(self, query: str) -> list[dict[str, object]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT e.id, e.project_id, e.entity_type, e.name, e.description
                FROM entities_fts f
                JOIN entities e ON e.id = f.rowid
                WHERE entities_fts MATCH ?
                ORDER BY e.name
                """,
                (query,),
            ).fetchall()
            return [
                {
                    "id": int(r["id"]),
                    "project_id": str(r["project_id"]),
                    "entity_type": str(r["entity_type"]),
                    "name": str(r["name"]),
                    "description": str(r["description"]),
                }
                for r in rows
            ]

    def append_audit(
        self, event_type: str, actor: str, details: Mapping[str, object] | None = None
    ) -> int:
        if event_type not in AUDIT_EVENT_TYPES:
            raise ValueError(f"Unknown audit event_type: {event_type!r}")
        now = _utc_now()
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO audit_log(ts, event_type, actor, details_json)
                VALUES (?, ?, ?, ?)
                """,
                (now, event_type, actor, json.dumps(dict(details or {}), sort_keys=True)),
            )
            self._conn.commit()
            return int(cur.lastrowid or 0)

    def get_audit_log(self) -> list[dict[str, object]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, ts, event_type, actor, details_json FROM audit_log ORDER BY id"
            ).fetchall()
            return [
                {
                    "id": int(r["id"]),
                    "ts": str(r["ts"]),
                    "event_type": str(r["event_type"]),
                    "actor": str(r["actor"]),
                    "details": json.loads(str(r["details_json"])),
                }
                for r in rows
            ]

    def lease_generation(
        self,
        project_id: str,
        stage_name: str,
        generation: int,
        holder_id: str,
        ttl_s: float,
    ) -> bool:
        now = time.time()
        expires = now + ttl_s
        with self._lock:
            row = self._conn.execute(
                """
                SELECT holder_id, expires_at_epoch
                FROM generation_leases
                WHERE project_id = ? AND stage_name = ? AND generation = ?
                """,
                (project_id, stage_name, generation),
            ).fetchone()
            if (
                row is not None
                and float(row["expires_at_epoch"]) > now
                and str(row["holder_id"]) != holder_id
            ):
                return False
            self._conn.execute(
                """
                INSERT OR REPLACE INTO generation_leases(
                    project_id, stage_name, generation, holder_id, expires_at_epoch
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (project_id, stage_name, generation, holder_id, expires),
            )
            self._conn.commit()
            return True

    def release_lease(
        self, project_id: str, stage_name: str, generation: int, holder_id: str
    ) -> bool:
        with self._lock:
            cur = self._conn.execute(
                """
                DELETE FROM generation_leases
                WHERE project_id = ? AND stage_name = ? AND generation = ? AND holder_id = ?
                """,
                (project_id, stage_name, generation, holder_id),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def upsert_mcp_session(self, session_id: str, client_name: str) -> None:
        now = _utc_now()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO mcp_sessions(session_id, client_name, created_at, last_seen_at, active)
                VALUES (?, ?, ?, ?, 1)
                ON CONFLICT(session_id) DO UPDATE SET
                    last_seen_at = excluded.last_seen_at,
                    active = 1
                """,
                (session_id, client_name, now, now),
            )
            self._conn.commit()
