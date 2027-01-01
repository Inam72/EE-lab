"""Inline Settings panel with EXACTLY 4 tabs: General, Tools, Projects, About."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from eelab.launcher.contracts import ThemeMode

SETTINGS_TABS: tuple[str, ...] = ("General", "Tools", "Projects", "About")


class SettingsPanel(QFrame):
    """Non-modal inline settings panel embedded inside LauncherMainWindow."""

    theme_changed = Signal(str)
    closed = Signal()

    def __init__(self, initial_theme: ThemeMode = "dark", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("settingsPanel")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        header = QHBoxLayout()
        title = QLabel("Settings", self)
        title.setObjectName("sectionHeader")
        header.addWidget(title, stretch=1)
        close_btn = QPushButton("Close", self)
        close_btn.clicked.connect(self._close)
        header.addWidget(close_btn)
        layout.addLayout(header)

        self.tabs = QTabWidget(self)
        self.tabs.addTab(self._build_general_tab(initial_theme), SETTINGS_TABS[0])
        self.tabs.addTab(self._build_tools_tab(), SETTINGS_TABS[1])
        self.tabs.addTab(self._build_projects_tab(), SETTINGS_TABS[2])
        self.tabs.addTab(self._build_about_tab(), SETTINGS_TABS[3])
        layout.addWidget(self.tabs)

        self.setVisible(False)

    def tab_titles(self) -> list[str]:
        return [self.tabs.tabText(i) for i in range(self.tabs.count())]

    def _build_general_tab(self, initial_theme: ThemeMode) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        row = QHBoxLayout()
        row.addWidget(QLabel("Theme:", page))
        self.theme_combo = QComboBox(page)
        self.theme_combo.addItems(["dark", "light"])
        self.theme_combo.setCurrentText(initial_theme)
        self.theme_combo.currentTextChanged.connect(self.theme_changed.emit)
        row.addWidget(self.theme_combo)
        row.addStretch(1)
        layout.addLayout(row)
        layout.addStretch(1)
        return page

    def _build_tools_tab(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.addWidget(QLabel("Configured tools are stored in launcher.db.", page))
        layout.addStretch(1)
        return page

    def _build_projects_tab(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.addWidget(QLabel("Trusted projects are stored in launcher.db.", page))
        layout.addStretch(1)
        return page

    def _build_about_tab(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.addWidget(QLabel("EE Lab Launcher UI (PySide6)", page))
        layout.addWidget(QLabel("Offline-first, daemon-independent launcher.", page))
        layout.addStretch(1)
        return page

    def _close(self) -> None:
        self.setVisible(False)
        self.closed.emit()
