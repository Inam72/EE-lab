"""VS Code launch-only adapter (Discovery + Lifecycle)."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from eelab.adapters.base import detect_executable, verify_file_loaded_by_marker
from eelab.shared.adapters.protocols import FileLoadStatus, LifecycleProbe, ToolInfo


class VSCodeAdapter:
    def detect(self) -> Sequence[ToolInfo]:
        return (detect_executable("vscode", ("code", "code-insiders")),)

    def is_running(self, tool_name: str) -> bool:
        return False

    def find_window(self, tool_name: str) -> int | None:
        return None

    def focus(self, tool_name: str) -> bool:
        return False

    def launch(self, tool_name: str, args: Sequence[str] = ()) -> int | None:
        return None

    def verify_file_loaded(self, path: Path) -> FileLoadStatus:
        return verify_file_loaded_by_marker(path, open_handles=())

    def probe_lifecycle(self, tool_name: str) -> LifecycleProbe:
        return LifecycleProbe(
            tool_name=tool_name,
            process_behavior="single_instance_ipc",
            window_behavior="multi_window",
            document_behavior="tabbed",
            file_open_mechanism="argv_reuse",
            focus_success_rate=1.0,
            status=FileLoadStatus.VERIFIED,
        )
