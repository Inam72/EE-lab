"""Typed CRUD repository for launcher.db."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from eelab.launcher.db.schema import init_launcher_db


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True, slots=True)
class ToolRecord:
    tool_id: str
    name: str
    executable: str
    is_pipeline_tool: bool
    installed: bool
    default_args: tuple[str, ...]
    install_hint: str


@dataclass(frozen=True, slots=True)
class RecentRecord:
    recent_id: int
    tool_id: str
    file_path: str
    label: str
    last_opened_at: str


@dataclass(frozen=True, slots=True)
class PinnedRecord:
    item_id: str
    tool_id: str
    file_path: str | None
    label: str
    sort_order: int


@dataclass(frozen=True, slots=True)
class TemplateRecord:
    template_id: str
    tool_id: str
    name: str
    template_path: str
    description: str


@dataclass(frozen=True, slots=True)
class TrustedProjectRecord:
    project_id: str
    project_path: str
    trusted_at: str


class LauncherRepository:
    """Owns read/write access to launcher.db."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._conn: sqlite3.Connection = init_launcher_db(db_path)

    def close(self) -> None:
        """Close the SQLite connection."""
        self._conn.close()

    def upsert_tool(
        self,
        tool_id: str,
        name: str,
        executable: str,
        is_pipeline_tool: bool = False,
        installed: bool = True,
        default_args: list[str] | None = None,
        install_hint: str = "",
    ) -> None:
        args_json = json.dumps(default_args or [])
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO tools (
                    tool_id, name, executable, is_pipeline_tool,
                    installed, default_args_json, install_hint, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(tool_id) DO UPDATE SET
                    name = excluded.name,
                    executable = excluded.executable,
                    is_pipeline_tool = excluded.is_pipeline_tool,
                    installed = excluded.installed,
                    default_args_json = excluded.default_args_json,
                    install_hint = excluded.install_hint,
                    updated_at = excluded.updated_at
                """,
                (
                    tool_id,
                    name,
                    executable,
                    int(is_pipeline_tool),
                    int(installed),
                    args_json,
                    install_hint,
                    _utc_now(),
                ),
            )

    def list_tools(self) -> list[ToolRecord]:
        rows = self._conn.execute(
            "SELECT tool_id, name, executable, is_pipeline_tool, installed, default_args_json, install_hint "
            "FROM tools ORDER BY name ASC"
        ).fetchall()
        result: list[ToolRecord] = []
        for row in rows:
            raw_args = json.loads(str(row["default_args_json"]))
            parsed_args = tuple(str(a) for a in raw_args) if isinstance(raw_args, list) else ()
            result.append(
                ToolRecord(
                    tool_id=str(row["tool_id"]),
                    name=str(row["name"]),
                    executable=str(row["executable"]),
                    is_pipeline_tool=bool(row["is_pipeline_tool"]),
                    installed=bool(row["installed"]),
                    default_args=parsed_args,
                    install_hint=str(row["install_hint"]),
                )
            )
        return result

    def get_tool(self, tool_id: str) -> ToolRecord | None:
        row = self._conn.execute(
            "SELECT tool_id, name, executable, is_pipeline_tool, installed, default_args_json, install_hint "
            "FROM tools WHERE tool_id = ?",
            (tool_id,),
        ).fetchone()
        if row is None:
            return None
        raw_args = json.loads(str(row["default_args_json"]))
        parsed_args = tuple(str(a) for a in raw_args) if isinstance(raw_args, list) else ()
        return ToolRecord(
            tool_id=str(row["tool_id"]),
            name=str(row["name"]),
            executable=str(row["executable"]),
            is_pipeline_tool=bool(row["is_pipeline_tool"]),
            installed=bool(row["installed"]),
            default_args=parsed_args,
            install_hint=str(row["install_hint"]),
        )

    def record_recent(self, tool_id: str, file_path: str, label: str) -> None:
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO recents (tool_id, file_path, label, last_opened_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(tool_id, file_path) DO UPDATE SET
                    label = excluded.label,
                    last_opened_at = excluded.last_opened_at
                """,
                (tool_id, file_path, label, _utc_now()),
            )

    def list_recents(self, limit: int = 20) -> list[RecentRecord]:
        rows = self._conn.execute(
            "SELECT recent_id, tool_id, file_path, label, last_opened_at "
            "FROM recents ORDER BY last_opened_at DESC, recent_id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [
            RecentRecord(
                recent_id=int(row["recent_id"]),
                tool_id=str(row["tool_id"]),
                file_path=str(row["file_path"]),
                label=str(row["label"]),
                last_opened_at=str(row["last_opened_at"]),
            )
            for row in rows
        ]

    def remove_recent(self, recent_id: int) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM recents WHERE recent_id = ?", (recent_id,))

    def pin_item(
        self,
        item_id: str,
        tool_id: str,
        file_path: str | None,
        label: str,
        sort_order: int = 0,
    ) -> None:
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO pinned (item_id, tool_id, file_path, label, sort_order, pinned_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(item_id) DO UPDATE SET
                    tool_id = excluded.tool_id,
                    file_path = excluded.file_path,
                    label = excluded.label,
                    sort_order = excluded.sort_order,
                    pinned_at = excluded.pinned_at
                """,
                (item_id, tool_id, file_path, label, sort_order, _utc_now()),
            )

    def unpin_item(self, item_id: str) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM pinned WHERE item_id = ?", (item_id,))

    def list_pinned(self) -> list[PinnedRecord]:
        rows = self._conn.execute(
            "SELECT item_id, tool_id, file_path, label, sort_order "
            "FROM pinned ORDER BY sort_order ASC, pinned_at DESC"
        ).fetchall()
        return [
            PinnedRecord(
                item_id=str(row["item_id"]),
                tool_id=str(row["tool_id"]),
                file_path=str(row["file_path"]) if row["file_path"] is not None else None,
                label=str(row["label"]),
                sort_order=int(row["sort_order"]),
            )
            for row in rows
        ]

    def add_template(
        self,
        template_id: str,
        tool_id: str,
        name: str,
        template_path: str,
        description: str = "",
    ) -> None:
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO templates (template_id, tool_id, name, template_path, description, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(template_id) DO UPDATE SET
                    tool_id = excluded.tool_id,
                    name = excluded.name,
                    template_path = excluded.template_path,
                    description = excluded.description
                """,
                (template_id, tool_id, name, template_path, description, _utc_now()),
            )

    def list_templates(self) -> list[TemplateRecord]:
        rows = self._conn.execute(
            "SELECT template_id, tool_id, name, template_path, description "
            "FROM templates ORDER BY name ASC"
        ).fetchall()
        return [
            TemplateRecord(
                template_id=str(row["template_id"]),
                tool_id=str(row["tool_id"]),
                name=str(row["name"]),
                template_path=str(row["template_path"]),
                description=str(row["description"]),
            )
            for row in rows
        ]

    def set_file_association(self, extension: str, tool_id: str) -> None:
        normalized = extension.lower() if extension.startswith(".") else f".{extension.lower()}"
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO file_associations (extension, tool_id, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(extension) DO UPDATE SET
                    tool_id = excluded.tool_id,
                    updated_at = excluded.updated_at
                """,
                (normalized, tool_id, _utc_now()),
            )

    def get_tool_for_extension(self, extension: str) -> str | None:
        normalized = extension.lower() if extension.startswith(".") else f".{extension.lower()}"
        row = self._conn.execute(
            "SELECT tool_id FROM file_associations WHERE extension = ?",
            (normalized,),
        ).fetchone()
        if row is None:
            return None
        return str(row["tool_id"])

    def set_pref(self, key: str, value: str) -> None:
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO ui_prefs (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_at = excluded.updated_at
                """,
                (key, value, _utc_now()),
            )

    def get_pref(self, key: str, default: str | None = None) -> str | None:
        row = self._conn.execute(
            "SELECT value FROM ui_prefs WHERE key = ?",
            (key,),
        ).fetchone()
        if row is None:
            return default
        return str(row["value"])

    def trust_project(self, project_id: str, project_path: str) -> None:
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO trusted_projects (project_id, project_path, trusted_at)
                VALUES (?, ?, ?)
                ON CONFLICT(project_id) DO UPDATE SET
                    project_path = excluded.project_path,
                    trusted_at = excluded.trusted_at
                """,
                (project_id, project_path, _utc_now()),
            )

    def untrust_project(self, project_id: str) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM trusted_projects WHERE project_id = ?", (project_id,))

    def is_project_trusted(self, project_id: str) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM trusted_projects WHERE project_id = ?",
            (project_id,),
        ).fetchone()
        return row is not None

    def list_trusted_projects(self) -> list[TrustedProjectRecord]:
        rows = self._conn.execute(
            "SELECT project_id, project_path, trusted_at FROM trusted_projects ORDER BY project_id ASC"
        ).fetchall()
        return [
            TrustedProjectRecord(
                project_id=str(row["project_id"]),
                project_path=str(row["project_path"]),
                trusted_at=str(row["trusted_at"]),
            )
            for row in rows
        ]
