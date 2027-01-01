"""Primary PySide6 QMainWindow for eelab-ui (Bit 2 UI contract)."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction, QClipboard, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from eelab.launcher.contracts import AdapterLifecycle, BadgeState, BadgeUpdate, LaunchMode, ThemeMode
from eelab.launcher.db.repository import LauncherRepository
from eelab.launcher.ipc.client import DaemonIpcClient
from eelab.launcher.launch import ToolLauncher
from eelab.launcher.ui.palette import CommandPaletteWidget, PaletteAction
from eelab.launcher.ui.settings_panel import SettingsPanel
from eelab.launcher.ui.theme import build_palette_stylesheet, is_windows_high_contrast
from eelab.launcher.ui.widgets import (
    ActionStrip,
    ContextualPill,
    InlineConfirmBar,
    ProjectCard,
    ShortcutOverlay,
    ToastBanner,
    ToolTile,
)

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class StartupTimings:
    """In-app timing instrumentation for Step 0 startup budgets."""

    process_start_ns: int = 0
    window_visible_ms: float = 0.0
    search_focusable_ms: float = 0.0
    interactive_ready_ms: float = 0.0


class LauncherMainWindow(QMainWindow):
    """Native PySide6 launcher window — no menu bar, no sidebar, no wizard, no modals."""

    tool_launched = Signal(str, str)
    start_daemon_requested = Signal()

    def __init__(
        self,
        repository: LauncherRepository,
        ipc_client: DaemonIpcClient | None = None,
        tool_launcher: ToolLauncher | None = None,
        adapters: dict[str, AdapterLifecycle] | None = None,
        daemon_online: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.repository = repository
        self.ipc_client = ipc_client
        self.tool_launcher = tool_launcher or ToolLauncher()
        self.adapters: dict[str, AdapterLifecycle] = dict(adapters or {})
        self.daemon_online = daemon_online
        self.timings = StartupTimings(process_start_ns=time.perf_counter_ns())

        self._badges: dict[tuple[str, str], BadgeUpdate] = {}
        self._project_cards: dict[str, ProjectCard] = {}
        self._tiles: list[ToolTile] = []
        self._selected_file_path: str = ""
        self._stale_count: int = 0
        self._is_running: bool = False
        self._can_snapshot: bool = False
        self._can_publish: bool = False

        saved_theme = self.repository.get_pref("theme", "dark")
        self._theme: ThemeMode = "light" if saved_theme == "light" else "dark"
        self._high_contrast: bool = is_windows_high_contrast()

        self.setWindowTitle("EE Lab")
        self.resize(960, 680)
        # Contract: NO menu bar
        self.menuBar().setVisible(False)
        self.setStyleSheet(
            build_palette_stylesheet(self._theme, high_contrast=self._high_contrast)
        )

        self._build_layout()
        self._build_shortcuts()
        self._refresh_rows()
        self._refresh_pills()
        self._refresh_action_buttons()

    def _build_layout(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(16, 14, 16, 12)
        root.setSpacing(10)

        # Top search bar + visible action buttons (buttons-first, typing-second)
        top_row = QHBoxLayout()
        self.search_input = QLineEdit(central)
        self.search_input.setObjectName("searchInput")
        self.search_input.setPlaceholderText(
            "Search tools, files, projects…  (Ctrl+K for palette)"
        )
        self.search_input.textChanged.connect(self._filter_tiles)
        top_row.addWidget(self.search_input, stretch=1)

        self.visible_action_buttons: dict[str, QPushButton] = {}
        self.btn_palette = QPushButton("Palette", central)
        self.btn_palette.setToolTip("Open command palette (Ctrl+K)")
        self.btn_palette.clicked.connect(self.toggle_palette)
        top_row.addWidget(self.btn_palette)
        self.visible_action_buttons["open_palette"] = self.btn_palette

        self.btn_replay = QPushButton("Replay", central)
        self.btn_replay.clicked.connect(self.run_stale_stages)
        top_row.addWidget(self.btn_replay)
        self.visible_action_buttons["run_stale"] = self.btn_replay

        self.btn_settings = QPushButton("Settings", central)
        self.btn_settings.setToolTip("Open inline settings panel")
        self.btn_settings.clicked.connect(self.toggle_settings)
        top_row.addWidget(self.btn_settings)
        self.visible_action_buttons["open_settings"] = self.btn_settings

        self.btn_shortcuts = QPushButton("?", central)
        self.btn_shortcuts.setFixedWidth(30)
        self.btn_shortcuts.setToolTip("Toggle keyboard shortcuts (?)")
        self.btn_shortcuts.clicked.connect(self.toggle_shortcuts)
        top_row.addWidget(self.btn_shortcuts)
        self.visible_action_buttons["toggle_shortcuts"] = self.btn_shortcuts

        root.addLayout(top_row)

        # Contextual pills container
        self.pills_layout = QHBoxLayout()
        self.pills_layout.setSpacing(6)
        root.addLayout(self.pills_layout)

        self.toast = ToastBanner(central)

        # Contextual action strip (hidden when no actions apply)
        self.action_strip = ActionStrip(central)
        self.action_strip.run_stale_clicked.connect(self.run_stale_stages)
        self.action_strip.cancel_clicked.connect(self.cancel_active_stage)
        self.action_strip.snapshot_clicked.connect(
            lambda: self.toast.show_message("Snapshot requested")
        )
        self.action_strip.publish_clicked.connect(
            lambda: self.toast.show_message("Publish requested")
        )
        root.addWidget(self.action_strip)

        # Inline non-modal overlays
        self.confirm_bar = InlineConfirmBar(central)
        root.addWidget(self.confirm_bar)

        self.command_palette = CommandPaletteWidget(central)
        self.command_palette.action_triggered.connect(self._execute_palette_action)
        self.command_palette.query_submitted.connect(self._handle_palette_query)
        root.addWidget(self.command_palette)

        self.settings_panel = SettingsPanel(initial_theme=self._theme, parent=central)
        self.settings_panel.theme_changed.connect(self.set_theme)
        root.addWidget(self.settings_panel)

        self.shortcut_overlay = ShortcutOverlay(central)
        root.addWidget(self.shortcut_overlay)

        # Scrollable main body: strictly 3 tile rows + active project cards
        scroll = QScrollArea(central)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        body = QWidget(scroll)
        self.body_layout = QVBoxLayout(body)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(12)

        self._section_headers: list[str] = ["Recents", "Pinned", "Templates"]
        self.recents_layout = self._add_section("Recents")
        self.pinned_layout = self._add_section("Pinned")
        self.templates_layout = self._add_section("Templates")

        self.projects_header = QLabel("ACTIVE PROJECTS", body)
        self.projects_header.setObjectName("sectionHeader")
        self.projects_header.setVisible(False)
        self.body_layout.addWidget(self.projects_header)
        self.projects_layout = QVBoxLayout()
        self.projects_layout.setSpacing(6)
        self.body_layout.addLayout(self.projects_layout)

        self.body_layout.addStretch(1)
        scroll.setWidget(body)
        root.addWidget(scroll, stretch=1)

        root.addWidget(self.toast)

    def _add_section(self, title: str) -> QVBoxLayout:
        header = QLabel(title.upper(), self)
        header.setObjectName("sectionHeader")
        self.body_layout.addWidget(header)
        row_layout = QVBoxLayout()
        row_layout.setSpacing(6)
        self.body_layout.addLayout(row_layout)
        return row_layout

    def section_titles(self) -> list[str]:
        return list(self._section_headers)

    def _build_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+K"), self, self.toggle_palette)
        QShortcut(QKeySequence("Ctrl+R"), self, self.run_stale_stages)
        QShortcut(QKeySequence("Ctrl+E"), self, self._reveal_selected_path)
        QShortcut(QKeySequence("Ctrl+C"), self, self._copy_selected_path)
        QShortcut(QKeySequence("Ctrl+Return"), self, self._launch_selected_elevated)
        QShortcut(QKeySequence("Ctrl+Enter"), self, self._launch_selected_elevated)
        QShortcut(QKeySequence("?"), self, self.toggle_shortcuts)
        QShortcut(QKeySequence("Escape"), self, self._dismiss_overlays)

    def mark_interactive_ready(self) -> StartupTimings:
        """Record interactive-ready timings and focus search input."""
        now_ns = time.perf_counter_ns()
        elapsed_ms = (now_ns - self.timings.process_start_ns) / 1_000_000.0
        if self.timings.window_visible_ms == 0.0:
            self.timings.window_visible_ms = elapsed_ms
        self.search_input.setFocus(Qt.FocusReason.ActiveWindowFocusReason)
        focus_ns = time.perf_counter_ns()
        self.timings.search_focusable_ms = (focus_ns - now_ns) / 1_000_000.0
        self.timings.interactive_ready_ms = (focus_ns - self.timings.process_start_ns) / 1_000_000.0
        return self.timings

    def palette_actions(self) -> list[PaletteAction]:
        replay_enabled = self._stale_count > 0
        return [
            PaletteAction(
                action_id="open_palette",
                label="Open command palette",
                enabled=True,
                tooltip="Open command palette (Ctrl+K)",
                callback=self.toggle_palette,
            ),
            PaletteAction(
                action_id="run_stale",
                label=f"Run stale ({self._stale_count})",
                enabled=replay_enabled,
                tooltip=f"Run {self._stale_count} stale stage(s)",
                disabled_reason="No stale stages to run",
                callback=self.run_stale_stages,
            ),
            PaletteAction(
                action_id="open_settings",
                label="Settings",
                enabled=True,
                tooltip="Open inline settings panel",
                callback=self.toggle_settings,
            ),
            PaletteAction(
                action_id="toggle_shortcuts",
                label="Keyboard shortcuts",
                enabled=True,
                tooltip="Toggle keyboard shortcuts (?)",
                callback=self.toggle_shortcuts,
            ),
        ]

    def _refresh_action_buttons(self) -> None:
        replay_enabled = self._stale_count > 0
        self.btn_replay.setEnabled(replay_enabled)
        self.btn_replay.setToolTip(
            f"Run {self._stale_count} stale stage(s) (Ctrl+R)"
            if replay_enabled
            else "No stale stages to run"
        )
        self.command_palette.set_actions(self.palette_actions())

    def _clear_layout(self, layout: QVBoxLayout | QHBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            if item is None:
                continue
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _refresh_rows(self) -> None:
        self._tiles.clear()
        self._clear_layout(self.recents_layout)
        self._clear_layout(self.pinned_layout)
        self._clear_layout(self.templates_layout)

        tools_by_id = {t.tool_id: t for t in self.repository.list_tools()}

        for rec in self.repository.list_recents():
            tool = tools_by_id.get(rec.tool_id)
            badge_state: BadgeState | None = None
            badge_detail = ""
            if tool is not None and tool.is_pipeline_tool:
                badge_state = "unknown" if not self.daemon_online else "never"
                badge_detail = "Daemon offline" if not self.daemon_online else "Never run"
            tile = ToolTile(
                tool_id=rec.tool_id,
                label=rec.label,
                file_path=rec.file_path,
                badge_state=badge_state,
                badge_detail=badge_detail,
                installed=tool.installed if tool else True,
            )
            tile.launched.connect(self._on_tile_launched)
            tile.menu_action.connect(self._on_tile_menu_action)
            self.recents_layout.addWidget(tile)
            self._tiles.append(tile)

        for pin in self.repository.list_pinned():
            tool = tools_by_id.get(pin.tool_id)
            tile = ToolTile(
                tool_id=pin.tool_id,
                label=pin.label,
                file_path=pin.file_path,
                badge_state=None,
                installed=tool.installed if tool else True,
            )
            tile.launched.connect(self._on_tile_launched)
            tile.menu_action.connect(self._on_tile_menu_action)
            self.pinned_layout.addWidget(tile)
            self._tiles.append(tile)

        for tpl in self.repository.list_templates():
            tool = tools_by_id.get(tpl.tool_id)
            tile = ToolTile(
                tool_id=tpl.tool_id,
                label=tpl.name,
                file_path=tpl.template_path,
                badge_state=None,
                installed=tool.installed if tool else True,
            )
            tile.launched.connect(self._on_tile_launched)
            tile.menu_action.connect(self._on_tile_menu_action)
            self.templates_layout.addWidget(tile)
            self._tiles.append(tile)

    def _refresh_pills(self) -> None:
        self._clear_layout(self.pills_layout)
        if not self.daemon_online:
            pill = ContextualPill(
                "daemon_offline",
                "Daemon not running",
                primary_label="Start",
            )
            pill.triggered.connect(lambda _id: self.start_daemon_requested.emit())
            self.pills_layout.addWidget(pill)

        for tool in self.repository.list_tools():
            if not tool.installed:
                pill = ContextualPill(
                    f"install:{tool.tool_id}",
                    f"Install missing tool: {tool.name}",
                    primary_label="Install",
                )
                pill.triggered.connect(
                    lambda _id, name=tool.name: self.toast.show_message(f"Install requested: {name}")
                )
                self.pills_layout.addWidget(pill)
        self.pills_layout.addStretch(1)

    def add_contextual_pill(
        self,
        pill_id: str,
        text: str,
        primary_label: str = "Action",
        secondary_label: str | None = None,
    ) -> ContextualPill:
        pill = ContextualPill(pill_id, text, primary_label, secondary_label, self)
        self.pills_layout.insertWidget(0, pill)
        return pill

    def set_project_stages(
        self,
        project_id: str,
        project_name: str,
        stages: dict[str, tuple[BadgeState, str]],
    ) -> ProjectCard:
        existing = self._project_cards.get(project_id)
        if existing is not None:
            for stage_name, (state, detail) in stages.items():
                existing.update_stage(stage_name, state, detail)
            return existing
        card = ProjectCard(project_id, project_name, stages, self)
        card.stage_action.connect(self._on_stage_action)
        self._project_cards[project_id] = card
        self.projects_layout.addWidget(card)
        self.projects_header.setVisible(True)
        return card

    def apply_badge_update(self, update: BadgeUpdate) -> None:
        self._badges[(update.project_id, update.stage_name)] = update
        card = self._project_cards.get(update.project_id)
        if card is not None:
            card.update_stage(update.stage_name, update.state, update.detail)

    def update_action_context(
        self,
        *,
        stale_count: int,
        is_running: bool,
        can_snapshot: bool,
        can_publish: bool,
    ) -> None:
        self._stale_count = stale_count
        self._is_running = is_running
        self._can_snapshot = can_snapshot
        self._can_publish = can_publish
        self.action_strip.update_state(
            stale_count=stale_count,
            is_running=is_running,
            can_snapshot=can_snapshot,
            can_publish=can_publish,
        )
        self._refresh_action_buttons()

    def set_theme(self, theme: str) -> None:
        mode: ThemeMode = "light" if theme == "light" else "dark"
        self._theme = mode
        self.repository.set_pref("theme", mode)
        self.setStyleSheet(
            build_palette_stylesheet(mode, high_contrast=self._high_contrast)
        )

    def toggle_palette(self) -> None:
        if self.command_palette.isVisible():
            self.command_palette.close_palette()
        else:
            self.command_palette.set_actions(self.palette_actions())
            self.command_palette.open_palette()

    def toggle_settings(self) -> None:
        self.settings_panel.setVisible(not self.settings_panel.isVisible())

    def toggle_shortcuts(self) -> None:
        self.shortcut_overlay.setVisible(not self.shortcut_overlay.isVisible())

    def run_stale_stages(self) -> None:
        if self._stale_count <= 0:
            self.toast.show_message("No stale stages to run")
            return
        if self.ipc_client is not None:
            for (project_id, stage_name), badge in self._badges.items():
                if badge.state == "stale":
                    self.ipc_client.run_stage(project_id, stage_name)
        self.toast.show_message(f"Triggered {self._stale_count} stale stage(s)")

    def cancel_active_stage(self) -> None:
        if self.ipc_client is not None:
            for (project_id, stage_name) in self._badges:
                self.ipc_client.cancel_stage(project_id, stage_name)
                break
        self.toast.show_message("Cancel requested")

    def _on_tile_launched(self, tool_id: str, file_path: str, mode: LaunchMode = "resume") -> None:
        tool = self.repository.get_tool(tool_id)
        if tool is None:
            self.toast.show_message(f"Unknown tool: {tool_id}")
            return
        if not tool.installed:
            self.toast.show_message(f"Install required: {tool.name}")
            return
        self._selected_file_path = file_path
        target = Path(file_path) if file_path else None
        result = self.tool_launcher.launch_tool(
            tool_id=tool.tool_id,
            executable=tool.executable,
            file_path=target,
            mode=mode,
            adapter=self.adapters.get(tool.tool_id),
            extra_args=tool.default_args,
        )
        if target is not None and mode != "blank":
            self.repository.record_recent(tool.tool_id, str(target), target.name)
        self.tool_launched.emit(tool_id, file_path)
        self.toast.show_message(f"{tool.name}: {result.action}")

    def _on_tile_menu_action(self, tool_id: str, file_path: str, action_label: str) -> None:
        if action_label == "Open":
            self._on_tile_launched(tool_id, file_path, mode="resume")
        elif action_label == "Open blank":
            self._on_tile_launched(tool_id, "", mode="blank")
        elif action_label == "Copy path":
            self._copy_text(file_path)
        elif action_label == "Pin":
            item_id = f"pin:{tool_id}:{file_path}"
            label = Path(file_path).name if file_path else tool_id
            self.repository.pin_item(item_id, tool_id, file_path or None, label)
            self._refresh_rows()
            self.toast.show_message(f"Pinned {label}")
        elif action_label == "Remove":
            self.confirm_bar.ask(
                f"Remove {tool_id} from recents?",
                "Remove",
                lambda: self._remove_recent_by_path(tool_id, file_path),
            )
        elif action_label == "Run stage":
            if self.ipc_client is not None:
                self.ipc_client.run_stage(tool_id, "default")
            self.toast.show_message(f"Run stage requested for {tool_id}")
        else:
            self.toast.show_message(f"{action_label}: {tool_id}")

    def _remove_recent_by_path(self, tool_id: str, file_path: str) -> None:
        for rec in self.repository.list_recents():
            if rec.tool_id == tool_id and rec.file_path == file_path:
                self.repository.remove_recent(rec.recent_id)
                break
        self._refresh_rows()
        self.toast.show_message("Removed from recents")

    def _on_stage_action(self, project_id: str, stage_name: str, action: str) -> None:
        if self.ipc_client is not None:
            if action in {"run", "retry"}:
                self.ipc_client.run_stage(project_id, stage_name)
            elif action == "cancel":
                self.ipc_client.cancel_stage(project_id, stage_name)
        self.toast.show_message(f"{project_id}/{stage_name}: {action}")

    def _filter_tiles(self, query: str) -> None:
        needle = query.strip().lower()
        for tile in self._tiles:
            visible = (
                not needle
                or needle in tile.label_text.lower()
                or needle in tile.tool_id.lower()
                or (tile.file_path is not None and needle in tile.file_path.lower())
            )
            tile.setVisible(visible)

    def _execute_palette_action(self, action_id: str) -> None:
        for action in self.palette_actions():
            if action.action_id == action_id and action.callback is not None:
                action.callback()
                return

    def _handle_palette_query(self, mode: str, query: str) -> None:
        self.toast.show_message(f"[{mode}] {query}")

    def _reveal_selected_path(self) -> None:
        self.toast.show_message(f"Reveal: {self._selected_file_path or 'no selection'}")

    def _copy_selected_path(self) -> None:
        self._copy_text(self._selected_file_path)

    def _copy_text(self, text: str) -> None:
        clipboard: QClipboard | None = QGuiApplication.clipboard()
        if clipboard is not None and text:
            clipboard.setText(text)
            self.toast.show_message("Path copied")

    def _launch_selected_elevated(self) -> None:
        if self._tiles:
            first = self._tiles[0]
            self._on_tile_launched(first.tool_id, first.file_path or "", mode="elevated")

    def _dismiss_overlays(self) -> None:
        self.command_palette.setVisible(False)
        self.shortcut_overlay.setVisible(False)
        self.settings_panel.setVisible(False)
        self.confirm_bar.dismiss()

    def setup_tray_icon(self) -> QSystemTrayIcon | None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return None
        tray = QSystemTrayIcon(self)
        tray.setToolTip("EE Lab")
        show_action = QAction("Show EE Lab", tray)
        show_action.triggered.connect(self.reopen_from_tray)
        quit_action = QAction("Quit", tray)
        quit_action.triggered.connect(self.close)
        tray.activated.connect(lambda _reason: self.reopen_from_tray())
        tray.show()
        return tray

    def reopen_from_tray(self) -> float:
        """Restore hidden window and focus search box (target ≤ 50ms p50)."""
        start_ns = time.perf_counter_ns()
        self.show()
        self.raise_()
        self.activateWindow()
        self.search_input.setFocus(Qt.FocusReason.ActiveWindowFocusReason)
        return (time.perf_counter_ns() - start_ns) / 1_000_000.0
