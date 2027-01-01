"""SQLite + FTS5 datasheet index with user confirm/reject/correct extraction queue."""
from __future__ import annotations

import hashlib
import json
import pathlib
import re
import sqlite3
from datetime import datetime, timezone
from typing import Any, Final, Mapping

from .pdf_parser import ParsedDatasheet, parse_datasheet_pdf

SCHEMA_SQL: Final[str] = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS pdfs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    path TEXT NOT NULL UNIQUE,
    sha256 TEXT NOT NULL,
    page_count INTEGER NOT NULL,
    indexed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS parts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pdf_id INTEGER NOT NULL REFERENCES pdfs(id) ON DELETE CASCADE,
    part_number TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    package TEXT NOT NULL,
    description TEXT NOT NULL,
    key_specs_json TEXT NOT NULL,
    recommended_op_json TEXT NOT NULL,
    full_text TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('pending', 'confirmed', 'rejected')),
    rejection_reason TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS limits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    part_id INTEGER NOT NULL REFERENCES parts(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    value REAL NOT NULL,
    unit TEXT NOT NULL,
    page INTEGER NOT NULL,
    raw_text TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pins (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    part_id INTEGER NOT NULL REFERENCES parts(id) ON DELETE CASCADE,
    pin_number INTEGER NOT NULL,
    name TEXT NOT NULL,
    direction TEXT NOT NULL,
    description TEXT NOT NULL,
    page INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS extractions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    part_id INTEGER NOT NULL REFERENCES parts(id) ON DELETE CASCADE,
    status TEXT NOT NULL CHECK(status IN ('pending', 'confirmed', 'rejected')),
    created_at TEXT NOT NULL,
    reviewed_at TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT ''
);

CREATE VIRTUAL TABLE IF NOT EXISTS parts_fts USING fts5(
    part_number,
    title,
    package,
    description,
    key_specs,
    full_text
);
"""

_DS_CMD_PIN_RE: Final[re.Pattern[str]] = re.compile(
    r"^\s*\?ds\s+([A-Za-z0-9_-]+)\s+pin\s+(\d+)\s*$", re.IGNORECASE
)
_DS_CMD_PART_RE: Final[re.Pattern[str]] = re.compile(
    r"^\s*\?ds\s+([A-Za-z0-9_-]+)\s*$", re.IGNORECASE
)


def default_datasheets_dir() -> pathlib.Path:
    """Return user datasheets watch directory without hardcoding OS user paths."""
    return pathlib.Path.home() / "ee-lab" / "datasheets"


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class DatasheetDB:
    """Owns datasheets.db schema, indexing, confirm/reject/correct flow, and FTS5 search."""

    def __init__(self, db_path: pathlib.Path | str) -> None:
        self.db_path = pathlib.Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA_SQL)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def _rebuild_fts_for_part(self, part_id: int) -> None:
        row = self._conn.execute(
            "SELECT id, part_number, title, package, description, key_specs_json, full_text FROM parts WHERE id = ?",
            (part_id,),
        ).fetchone()
        if row is None:
            return
        self._conn.execute("DELETE FROM parts_fts WHERE rowid = ?", (part_id,))
        self._conn.execute(
            "INSERT INTO parts_fts(rowid, part_number, title, package, description, key_specs, full_text) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                row["id"],
                row["part_number"],
                row["title"],
                row["package"],
                row["description"],
                row["key_specs_json"],
                row["full_text"],
            ),
        )

    def index_pdf(self, pdf_path: pathlib.Path | str) -> int:
        """Parse a PDF and queue its extraction for user confirmation. Returns extraction_id."""
        path = pathlib.Path(pdf_path).resolve()
        parsed: ParsedDatasheet = parse_datasheet_pdf(path)
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        now = _utc_now()

        cur = self._conn.cursor()
        cur.execute(
            "INSERT INTO pdfs(path, sha256, page_count, indexed_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(path) DO UPDATE SET sha256=excluded.sha256, page_count=excluded.page_count, indexed_at=excluded.indexed_at",
            (str(path), sha, parsed.page_count, now),
        )
        pdf_row = cur.execute("SELECT id FROM pdfs WHERE path = ?", (str(path),)).fetchone()
        assert pdf_row is not None
        pdf_id = int(pdf_row["id"])

        existing = cur.execute("SELECT id FROM parts WHERE part_number = ?", (parsed.part_number,)).fetchone()
        if existing is not None:
            part_id = int(existing["id"])
            cur.execute("DELETE FROM limits WHERE part_id = ?", (part_id,))
            cur.execute("DELETE FROM pins WHERE part_id = ?", (part_id,))
            cur.execute("DELETE FROM extractions WHERE part_id = ?", (part_id,))
            cur.execute(
                "UPDATE parts SET pdf_id=?, title=?, package=?, description=?, key_specs_json=?, "
                "recommended_op_json=?, full_text=?, status='pending', rejection_reason='' WHERE id=?",
                (
                    pdf_id,
                    parsed.title,
                    parsed.package,
                    parsed.description,
                    json.dumps(parsed.key_specs),
                    json.dumps(parsed.recommended_op),
                    parsed.full_text,
                    part_id,
                ),
            )
        else:
            cur.execute(
                "INSERT INTO parts(pdf_id, part_number, title, package, description, key_specs_json, "
                "recommended_op_json, full_text, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending')",
                (
                    pdf_id,
                    parsed.part_number,
                    parsed.title,
                    parsed.package,
                    parsed.description,
                    json.dumps(parsed.key_specs),
                    json.dumps(parsed.recommended_op),
                    parsed.full_text,
                ),
            )
            part_id = int(cur.lastrowid)

        for lim in parsed.abs_max.values():
            cur.execute(
                "INSERT INTO limits(part_id, name, value, unit, page, raw_text) VALUES (?, ?, ?, ?, ?, ?)",
                (part_id, lim.name, lim.value, lim.unit, lim.page, lim.raw_text),
            )
        for pin in parsed.pins:
            cur.execute(
                "INSERT INTO pins(part_id, pin_number, name, direction, description, page) VALUES (?, ?, ?, ?, ?, ?)",
                (part_id, pin.pin_number, pin.name, pin.direction, pin.description, pin.page),
            )
        cur.execute(
            "INSERT INTO extractions(part_id, status, created_at) VALUES (?, 'pending', ?)",
            (part_id, now),
        )
        extraction_id = int(cur.lastrowid)
        self._rebuild_fts_for_part(part_id)
        self._conn.commit()
        return extraction_id

    def list_pending_extractions(self) -> list[dict[str, Any]]:
        """List extractions awaiting user confirm/reject/correct review."""
        rows = self._conn.execute(
            "SELECT e.id AS extraction_id, p.part_number, p.package, e.status, e.created_at, pdf.path "
            "FROM extractions e "
            "JOIN parts p ON p.id = e.part_id "
            "JOIN pdfs pdf ON pdf.id = p.pdf_id "
            "WHERE e.status = 'pending' ORDER BY e.id"
        ).fetchall()
        return [dict(r) for r in rows]

    def confirm_extraction(self, extraction_id: int, notes: str = "") -> None:
        """Mark a queued extraction as confirmed by the user."""
        row = self._conn.execute("SELECT part_id FROM extractions WHERE id = ?", (extraction_id,)).fetchone()
        if row is None:
            raise KeyError(f"Unknown extraction_id: {extraction_id}")
        part_id = int(row["part_id"])
        now = _utc_now()
        self._conn.execute(
            "UPDATE extractions SET status='confirmed', reviewed_at=?, notes=? WHERE id=?",
            (now, notes, extraction_id),
        )
        self._conn.execute(
            "UPDATE parts SET status='confirmed', rejection_reason='' WHERE id=?",
            (part_id,),
        )
        self._conn.commit()

    def reject_extraction(self, extraction_id: int, reason: str) -> None:
        """Reject a queued extraction so unverified values are never used by lint/lookup."""
        row = self._conn.execute("SELECT part_id FROM extractions WHERE id = ?", (extraction_id,)).fetchone()
        if row is None:
            raise KeyError(f"Unknown extraction_id: {extraction_id}")
        part_id = int(row["part_id"])
        now = _utc_now()
        self._conn.execute(
            "UPDATE extractions SET status='rejected', reviewed_at=?, notes=? WHERE id=?",
            (now, reason, extraction_id),
        )
        self._conn.execute(
            "UPDATE parts SET status='rejected', rejection_reason=? WHERE id=?",
            (reason, part_id),
        )
        self._conn.commit()

    def correct_extraction(
        self,
        extraction_id: int,
        limits_override: Mapping[str, tuple[float, str]] | None = None,
        package_override: str | None = None,
        notes: str = "User-corrected and confirmed",
    ) -> None:
        """Apply user corrections to an extraction and confirm it."""
        row = self._conn.execute("SELECT part_id FROM extractions WHERE id = ?", (extraction_id,)).fetchone()
        if row is None:
            raise KeyError(f"Unknown extraction_id: {extraction_id}")
        part_id = int(row["part_id"])
        if limits_override:
            for name, (val, unit) in limits_override.items():
                existing = self._conn.execute(
                    "SELECT id FROM limits WHERE part_id = ? AND name = ?", (part_id, name)
                ).fetchone()
                if existing is not None:
                    self._conn.execute(
                        "UPDATE limits SET value=?, unit=?, raw_text=? WHERE id=?",
                        (float(val), unit, f"USER_CORRECTED: {name}={val} {unit}", int(existing["id"])),
                    )
                else:
                    self._conn.execute(
                        "INSERT INTO limits(part_id, name, value, unit, page, raw_text) VALUES (?, ?, ?, ?, 0, ?)",
                        (part_id, name, float(val), unit, f"USER_CORRECTED: {name}={val} {unit}"),
                    )
        if package_override is not None:
            self._conn.execute("UPDATE parts SET package=? WHERE id=?", (package_override, part_id))
            self._rebuild_fts_for_part(part_id)
        self.confirm_extraction(extraction_id, notes=notes)

    def datasheet_lookup(self, part_number: str, include_pending: bool = False) -> dict[str, Any] | None:
        """Look up a confirmed datasheet card: {path, page_count, package, key_specs, limits, pins}."""
        allowed = ("confirmed", "pending") if include_pending else ("confirmed",)
        placeholders = ",".join("?" for _ in allowed)
        row = self._conn.execute(
            f"SELECT p.*, pdf.path, pdf.page_count FROM parts p "
            f"JOIN pdfs pdf ON pdf.id = p.pdf_id "
            f"WHERE UPPER(p.part_number) = UPPER(?) AND p.status IN ({placeholders})",
            (part_number.strip(), *allowed),
        ).fetchone()
        if row is None:
            return None
        part_id = int(row["id"])
        limit_rows = self._conn.execute(
            "SELECT name, value, unit, page, raw_text FROM limits WHERE part_id = ? ORDER BY name",
            (part_id,),
        ).fetchall()
        pin_rows = self._conn.execute(
            "SELECT pin_number, name, direction, description, page FROM pins WHERE part_id = ? ORDER BY pin_number",
            (part_id,),
        ).fetchall()
        limits = {
            r["name"]: {
                "value": float(r["value"]),
                "unit": r["unit"],
                "page": int(r["page"]),
                "raw_text": r["raw_text"],
            }
            for r in limit_rows
        }
        pins = [dict(r) for r in pin_rows]
        return {
            "part_number": row["part_number"],
            "title": row["title"],
            "package": row["package"],
            "path": row["path"],
            "page_count": int(row["page_count"]),
            "key_specs": json.loads(row["key_specs_json"]),
            "recommended_op": json.loads(row["recommended_op_json"]),
            "limits": limits,
            "pins": pins,
            "status": row["status"],
        }

    def search(self, query: str, limit: int = 10) -> list[dict[str, Any]]:
        """Full-text FTS5 search over indexed datasheets (confirmed parts only)."""
        q = query.strip()
        if not q:
            return []
        rows = self._conn.execute(
            "SELECT p.part_number, p.title, p.package, pdf.path, pdf.page_count, "
            "bm25(parts_fts) AS rank "
            "FROM parts_fts "
            "JOIN parts p ON p.id = parts_fts.rowid "
            "JOIN pdfs pdf ON pdf.id = p.pdf_id "
            "WHERE parts_fts MATCH ? AND p.status = 'confirmed' "
            "ORDER BY rank LIMIT ?",
            (q, limit),
        ).fetchall()
        return [dict(r) for r in rows]


def query_ds_command(db: DatasheetDB, command: str) -> dict[str, Any]:
    """Handle palette commands '?ds <PART>' and '?ds <PART> pin <N>'."""
    m_pin = _DS_CMD_PIN_RE.match(command)
    if m_pin is not None:
        part, pin_num = m_pin.group(1), int(m_pin.group(2))
        card = db.datasheet_lookup(part)
        if card is None:
            return {"kind": "not_found", "query": command}
        for pin in card["pins"]:
            if int(pin["pin_number"]) == pin_num:
                return {
                    "kind": "pin",
                    "part_number": card["part_number"],
                    "path": card["path"],
                    "pin": pin,
                }
        return {"kind": "pin_not_found", "part_number": card["part_number"], "pin_number": pin_num}

    m_part = _DS_CMD_PART_RE.match(command)
    if m_part is not None:
        part = m_part.group(1)
        card = db.datasheet_lookup(part)
        if card is None:
            return {"kind": "not_found", "query": command}
        return {"kind": "card", **card}

    raise ValueError(f"Unrecognized ?ds command syntax: {command!r}")


__all__ = [
    "DatasheetDB",
    "SCHEMA_SQL",
    "default_datasheets_dir",
    "query_ds_command",
]
