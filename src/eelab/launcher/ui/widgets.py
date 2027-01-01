"""Reusable PySide6 widgets enforcing the Bit 2 UI contract (no modals)."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEvent, QPoint, QPropertyAnimation, Qt, Signal
from PySide6.QtGui import QEnterEvent, QMouseEvent
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from eelab.launcher.contracts import BadgeState
from eelab.launcher.ui.theme import BADGE_COLORS, HOVER_FADE_MS, TOAST_SLIDE_MS

TILE_MENU_ACTIONS: tuple[str, ...] = (
    "Open",
    "Open blank",
    "Open folder",
    "Copy path",
    "Pin",
    "Remove",
    "Run stage",
    "View log",
    "Install",
)


class BadgeDot(QLabel):
    """Colour dot representing pipeline stage status. Hidden for non-pipeline tools."""

    def __init__(self, state: BadgeState | None, detail: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(10, 10)
        self.set_state(state, detail)

    def set_state(self, state: BadgeState | None, detail: str = "") -> None:
        self.state = state
        if state is None:
            self.setVisible(False)
            self.setToolTip("")
            return
        color = BADGE_COLORS[state]
        self.setStyleSheet(
            f"background-color: {color}; border-radius: 5px; border: none;"
        )
        self.setToolTip(detail or f"Status: {state}")
        self.setVisible(True)


class ToolTile(QFrame):
    """Single-click launcher tile with hover ⋮ menu and identical right-click menu."""

    launched = Signal(str, str)       # (tool_id, file_path or "")
    menu_action = Signal(str, str, str)  # (tool_id, file_path or "", action_label)

    def __init__(
        self,
        tool_id: str,
        label: str,
        file_path: str | None = None,
        badge_state: BadgeState | None = None,
        badge_detail: str = "",
        installed: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("toolTile")
        self.tool_id = tool_id
        self.label_text = label
        self.file_path = file_path
        self.installed = installed
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._hover_effect = QGraphicsOpacityEffect(self)
        self._hover_effect.setOpacity(0.92)
        self.setGraphicsEffect(self._hover_effect)
        self._fade_anim = QPropertyAnimation(self._hover_effect, b"opacity", self)
        self._fade_anim.setDuration(HOVER_FADE_MS)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(10, 8, 8, 8)
        outer.setSpacing(8)

        self.badge = BadgeDot(badge_state, badge_detail, self)
        outer.addWidget(self.badge)

        text_col = QVBoxLayout()
        text_col.setSpacing(1)
        self.title_label = QLabel(label, self)
        text_col.addWidget(self.title_label)
        if file_path:
            sub = QLabel(file_path, self)
            sub.setObjectName("sectionHeader")
            text_col.addWidget(sub)
        outer.addLayout(text_col, stretch=1)

        self.menu_button = QPushButton("⋮", self)
        self.menu_button.setFixedWidth(26)
        self.menu_button.setToolTip("More actions")
        self.menu_button.setVisible(False)
        self.menu_button.clicked.connect(self._open_menu_from_button)
        outer.addWidget(self.menu_button)

        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._open_menu_at)

    def build_context_menu(self) -> QMenu:
        menu = QMenu(self)
        for action_label in TILE_MENU_ACTIONS:
            act = menu.addAction(action_label)
            if action_label == "Install" and self.installed:
                act.setEnabled(False)
                act.setToolTip("Tool is already installed")
            elif action_label in {"Open", "Open blank"} and not self.installed:
                act.setEnabled(False)
                act.setToolTip("Install tool before launching")
            act.triggered.connect(
                lambda _checked=False, name=action_label: self.menu_action.emit(
                    self.tool_id, self.file_path or "", name
                )
            )
        return menu

    def _open_menu_from_button(self) -> None:
        menu = self.build_context_menu()
        menu.exec(self.menu_button.mapToGlobal(QPoint(0, self.menu_button.height())))

    def _open_menu_at(self, pos: QPoint) -> None:
        menu = self.build_context_menu()
        menu.exec(self.mapToGlobal(pos))

    def enterEvent(self, event: QEnterEvent) -> None:
        self.menu_button.setVisible(True)
        self._fade_anim.stop()
        self._fade_anim.setStartValue(self._hover_effect.opacity())
        self._fade_anim.setEndValue(1.0)
        self._fade_anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self.menu_button.setVisible(False)
        self._fade_anim.stop()
        self._fade_anim.setStartValue(self._hover_effect.opacity())
        self._fade_anim.setEndValue(0.92)
        self._fade_anim.start()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.launched.emit(self.tool_id, self.file_path or "")
        super().mouseReleaseEvent(event)


class ProjectCard(QFrame):
    """Active project card whose stage badges open an inline Run/Cancel/Retry/Log panel."""

    stage_action = Signal(str, str, str)  # (project_id, stage_name, action)

    def __init__(
        self,
        project_id: str,
        project_name: str,
        stages: dict[str, tuple[BadgeState, str]],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("projectCard")
        self.project_id = project_id
        self._stages = dict(stages)
        self._selected_stage: str | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)

        top = QHBoxLayout()
        title = QLabel(project_name, self)
        top.addWidget(title, stretch=1)

        self.stage_buttons: dict[str, QPushButton] = {}
        for stage_name, (state, detail) in self._stages.items():
            btn = QPushButton(f"● {stage_name}", self)
            btn.setToolTip(detail or f"{stage_name}: {state}")
            color = BADGE_COLORS[state]
            btn.setStyleSheet(f"QPushButton {{ border-left: 4px solid {color}; }}")
            btn.clicked.connect(lambda _checked=False, s=stage_name: self._toggle_stage_panel(s))
            self.stage_buttons[stage_name] = btn
            top.addWidget(btn)
        layout.addLayout(top)

        self.inline_panel = QFrame(self)
        self.inline_panel.setObjectName("inlinePanel")
        panel_layout = QHBoxLayout(self.inline_panel)
        panel_layout.setContentsMargins(8, 6, 8, 6)
        self.panel_label = QLabel("", self.inline_panel)
        panel_layout.addWidget(self.panel_label, stretch=1)

        for action in ("Run", "Cancel", "Retry", "Log"):
            abtn = QPushButton(action, self.inline_panel)
            abtn.clicked.connect(
                lambda _checked=False, a=action: self._emit_stage_action(a.lower())
            )
            panel_layout.addWidget(abtn)

        self.inline_panel.setVisible(False)
        layout.addWidget(self.inline_panel)

    def _toggle_stage_panel(self, stage_name: str) -> None:
        if self._selected_stage == stage_name and self.inline_panel.isVisible():
            self.inline_panel.setVisible(False)
            self._selected_stage = None
            return
        self._selected_stage = stage_name
        state, detail = self._stages[stage_name]
        self.panel_label.setText(f"{stage_name} — {state}" + (f" ({detail})" if detail else ""))
        self.inline_panel.setVisible(True)

    def _emit_stage_action(self, action: str) -> None:
        if self._selected_stage is not None:
            self.stage_action.emit(self.project_id, self._selected_stage, action)

    def update_stage(self, stage_name: str, state: BadgeState, detail: str) -> None:
        self._stages[stage_name] = (state, detail)
        btn = self.stage_buttons.get(stage_name)
        if btn is not None:
            color = BADGE_COLORS[state]
            btn.setToolTip(detail or f"{stage_name}: {state}")
            btn.setStyleSheet(f"QPushButton {{ border-left: 4px solid {color}; }}")
        if self._selected_stage == stage_name and not self.inline_panel.isHidden():
            self.panel_label.setText(f"{stage_name} — {state}" + (f" ({detail})" if detail else ""))


class ContextualPill(QFrame):
    """Single contextual pill for actionable prompts without modal popups."""

    triggered = Signal(str)
    secondary_triggered = Signal(str)

    def __init__(
        self,
        pill_id: str,
        text: str,
        primary_label: str = "Action",
        secondary_label: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("contextualPill")
        self.pill_id = pill_id

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 4, 8, 4)
        layout.setSpacing(6)
        layout.addWidget(QLabel(text, self))

        btn = QPushButton(primary_label, self)
        btn.clicked.connect(lambda: self.triggered.emit(self.pill_id))
        layout.addWidget(btn)

        if secondary_label is not None:
            sec = QPushButton(secondary_label, self)
            sec.clicked.connect(lambda: self.secondary_triggered.emit(self.pill_id))
            layout.addWidget(sec)


class ActionStrip(QFrame):
    """Contextual strip: Run stale (N), Cancel, Snapshot, Push/Publish. Hidden when empty."""

    run_stale_clicked = Signal()
    cancel_clicked = Signal()
    snapshot_clicked = Signal()
    publish_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("actionStrip")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(8)

        self.run_stale_button = QPushButton("Run stale (0)", self)
        self.run_stale_button.setObjectName("primaryButton")
        self.run_stale_button.clicked.connect(self.run_stale_clicked.emit)
        layout.addWidget(self.run_stale_button)

        self.cancel_button = QPushButton("Cancel", self)
        self.cancel_button.clicked.connect(self.cancel_clicked.emit)
        layout.addWidget(self.cancel_button)

        self.snapshot_button = QPushButton("Snapshot", self)
        self.snapshot_button.clicked.connect(self.snapshot_clicked.emit)
        layout.addWidget(self.snapshot_button)

        self.publish_button = QPushButton("Push/Publish", self)
        self.publish_button.clicked.connect(self.publish_clicked.emit)
        layout.addWidget(self.publish_button)

        layout.addStretch(1)
        self.setVisible(False)

    def update_state(
        self,
        *,
        stale_count: int,
        is_running: bool,
        can_snapshot: bool,
        can_publish: bool,
    ) -> None:
        self.run_stale_button.setText(f"Run stale ({stale_count})")
        self.run_stale_button.setVisible(stale_count > 0)
        self.run_stale_button.setEnabled(stale_count > 0)
        self.run_stale_button.setToolTip(
            f"Run {stale_count} stale stage(s)" if stale_count > 0 else "No stale stages to run"
        )

        self.cancel_button.setVisible(is_running)
        self.cancel_button.setEnabled(is_running)
        self.cancel_button.setToolTip("Cancel active stage run" if is_running else "No stage is running")

        self.snapshot_button.setVisible(can_snapshot)
        self.snapshot_button.setEnabled(can_snapshot)
        self.snapshot_button.setToolTip("Capture project snapshot" if can_snapshot else "Snapshot unavailable")

        self.publish_button.setVisible(can_publish)
        self.publish_button.setEnabled(can_publish)
        self.publish_button.setToolTip("Push/publish verified outputs" if can_publish else "Nothing ready to publish")

        any_visible = stale_count > 0 or is_running or can_snapshot or can_publish
        self.setVisible(any_visible)


class InlineConfirmBar(QFrame):
    """Non-modal inline 2-button confirmation bar (replaces QMessageBox)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("inlinePanel")
        self._on_confirm: Callable[[], None] | None = None

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        self.message_label = QLabel("", self)
        layout.addWidget(self.message_label, stretch=1)

        self.confirm_button = QPushButton("Confirm", self)
        self.confirm_button.setObjectName("primaryButton")
        self.confirm_button.clicked.connect(self._handle_confirm)
        layout.addWidget(self.confirm_button)

        self.cancel_button = QPushButton("Cancel", self)
        self.cancel_button.clicked.connect(self.dismiss)
        layout.addWidget(self.cancel_button)
        self.setVisible(False)

    def ask(self, message: str, confirm_label: str, on_confirm: Callable[[], None]) -> None:
        self.message_label.setText(message)
        self.confirm_button.setText(confirm_label)
        self._on_confirm = on_confirm
        self.setVisible(True)

    def _handle_confirm(self) -> None:
        cb = self._on_confirm
        self.dismiss()
        if cb is not None:
            cb()

    def dismiss(self) -> None:
        self._on_confirm = None
        self.setVisible(False)


class ToastBanner(QFrame):
    """200ms slide toast notification. No sound."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("toastBanner")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        self.label = QLabel("", self)
        layout.addWidget(self.label)
        self._anim = QPropertyAnimation(self, b"maximumHeight", self)
        self._anim.setDuration(TOAST_SLIDE_MS)
        self.setMaximumHeight(0)
        self.setVisible(False)

    def show_message(self, message: str) -> None:
        self.label.setText(message)
        self.setVisible(True)
        self._anim.stop()
        self._anim.setStartValue(0)
        self._anim.setEndValue(36)
        self._anim.start()

    def hide_message(self) -> None:
        self._anim.stop()
        self._anim.setStartValue(self.maximumHeight())
        self._anim.setEndValue(0)
        self._anim.start()
        self.setVisible(False)


class ShortcutOverlay(QFrame):
    """Inline keyboard shortcut overlay toggled with '?'."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("inlinePanel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        title = QLabel("Keyboard Shortcuts", self)
        title.setObjectName("sectionHeader")
        layout.addWidget(title)

        shortcuts = [
            "Ctrl+K — Command palette",
            "Ctrl+R — Replay / run stale",
            "Ctrl+E — Reveal in folder",
            "Ctrl+C — Copy path",
            "Ctrl+Enter — Launch elevated",
            "? — Toggle shortcut overlay",
            "Tab / Shift+Tab — Navigate",
            "Enter — Launch / confirm",
            "Escape — Dismiss overlay / palette",
        ]
        for line in shortcuts:
            layout.addWidget(QLabel(line, self))
        self.setVisible(False)
