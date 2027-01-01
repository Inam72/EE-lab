"""Ctrl+K command palette prefix parser, action registry, and inline overlay widget."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

PaletteMode = Literal["help", "action", "shell", "web", "search"]


@dataclass(frozen=True, slots=True)
class ParsedPaletteQuery:
    mode: PaletteMode
    query: str


@dataclass(frozen=True, slots=True)
class PaletteAction:
    action_id: str
    label: str
    enabled: bool = True
    tooltip: str = ""
    disabled_reason: str = ""
    callback: Callable[[], None] | None = None

    @property
    def effective_tooltip(self) -> str:
        if not self.enabled:
            return self.disabled_reason or "Action currently unavailable"
        return self.tooltip or self.label


def parse_palette_query(raw: str) -> ParsedPaletteQuery:
    """Parse Ctrl+K palette query prefixes per the UI contract.

    Prefixes:
      ?  -> help / calc / datasheet
      >  -> actions
      $  -> shell
      g: -> web
      plain text -> tools / files / projects
    """
    text = raw.strip()
    if text.startswith("?"):
        return ParsedPaletteQuery(mode="help", query=text[1:].strip())
    if text.startswith(">"):
        return ParsedPaletteQuery(mode="action", query=text[1:].strip())
    if text.startswith("$"):
        return ParsedPaletteQuery(mode="shell", query=text[1:].strip())
    if text.lower().startswith("g:"):
        return ParsedPaletteQuery(mode="web", query=text[2:].strip())
    return ParsedPaletteQuery(mode="search", query=text)


class CommandPaletteWidget(QFrame):
    """Non-modal inline command palette toggled by Ctrl+K."""

    action_triggered = Signal(str)
    query_submitted = Signal(str, str)  # (mode, query)
    dismissed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("inlinePanel")
        self._actions: list[PaletteAction] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)

        header = QHBoxLayout()
        title = QLabel("Command Palette  (? help  > actions  $ shell  g: web)")
        title.setObjectName("sectionHeader")
        header.addWidget(title)
        layout.addLayout(header)

        self.input = QLineEdit(self)
        self.input.setObjectName("paletteInput")
        self.input.setPlaceholderText("Type a tool, file, project, or prefix (? > $ g:)…")
        self.input.textChanged.connect(self._refresh_list)
        self.input.returnPressed.connect(self._submit_current)
        layout.addWidget(self.input)

        self.results = QListWidget(self)
        self.results.itemActivated.connect(self._activate_item)
        layout.addWidget(self.results)

        self.setVisible(False)

    def set_actions(self, actions: list[PaletteAction]) -> None:
        self._actions = list(actions)
        self._refresh_list(self.input.text())

    def open_palette(self, initial_text: str = "") -> None:
        self.input.setText(initial_text)
        self._refresh_list(initial_text)
        self.setVisible(True)
        self.input.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def close_palette(self) -> None:
        self.setVisible(False)
        self.dismissed.emit()

    def keyPressEvent(self, event: object) -> None:
        from PySide6.QtGui import QKeyEvent

        if isinstance(event, QKeyEvent) and event.key() == Qt.Key.Key_Escape:
            self.close_palette()
            event.accept()
            return
        super().keyPressEvent(event)  # type: ignore[arg-type]  # QKeyEvent forwarded to base

    def _refresh_list(self, text: str) -> None:
        parsed = parse_palette_query(text)
        self.results.clear()
        needle = parsed.query.lower()
        for action in self._actions:
            if parsed.mode == "action" or parsed.mode == "search":
                if needle and needle not in action.label.lower() and needle not in action.action_id.lower():
                    continue
            item = QListWidgetItem(action.label)
            item.setData(Qt.ItemDataRole.UserRole, action.action_id)
            item.setToolTip(action.effective_tooltip)
            if not action.enabled:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self.results.addItem(item)

    def _submit_current(self) -> None:
        current = self.results.currentItem()
        if current is not None and (current.flags() & Qt.ItemFlag.ItemIsEnabled):
            self._activate_item(current)
            return
        parsed = parse_palette_query(self.input.text())
        self.query_submitted.emit(parsed.mode, parsed.query)
        self.close_palette()

    def _activate_item(self, item: QListWidgetItem) -> None:
        action_id = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(action_id, str):
            self.action_triggered.emit(action_id)
        self.close_palette()
