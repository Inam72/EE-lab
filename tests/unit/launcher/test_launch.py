"""Unit tests for daemon-independent launch path and AdapterLifecycle integration."""

from __future__ import annotations

from pathlib import Path

from eelab.launcher.contracts import LaunchMode
from eelab.launcher.launch import ToolLauncher


class FakeAdapter:
    def __init__(self, running: bool, hwnd: int | None = 1234) -> None:
        self._running = running
        self._hwnd = hwnd
        self.focused: int | None = None
        self.launched: tuple[Path | None, LaunchMode] | None = None

    def is_running(self) -> bool:
        return self._running

    def find_window(self) -> int | None:
        return self._hwnd

    def focus(self) -> bool:
        self.focused = self._hwnd
        return self._hwnd is not None

    def launch(self, file_path: Path | None, mode: LaunchMode) -> int:
        self.launched = (file_path, mode)
        return 4242


def test_launch_focuses_existing_window_via_adapter() -> None:
    adapter = FakeAdapter(running=True, hwnd=99)
    launcher = ToolLauncher()
    result = launcher.launch_tool(
        tool_id="kicad",
        executable="/usr/bin/kicad",
        file_path=Path("/tmp/board.kicad_pro"),
        mode="resume",
        adapter=adapter,
    )
    assert result.action == "focused"
    assert adapter.focused == 99
    assert adapter.launched is None


def test_launch_uses_adapter_when_not_running() -> None:
    adapter = FakeAdapter(running=False, hwnd=None)
    launcher = ToolLauncher()
    result = launcher.launch_tool(
        tool_id="kicad",
        executable="/usr/bin/kicad",
        file_path=Path("/tmp/board.kicad_pro"),
        mode="resume",
        adapter=adapter,
    )
    assert result.action == "launched_adapter"
    assert result.pid == 4242
    assert adapter.launched == (Path("/tmp/board.kicad_pro"), "resume")


def test_launch_without_adapter_uses_plain_spawn_daemon_independent() -> None:
    spawned: list[tuple[list[str], bool]] = []

    def fake_popen(argv: list[str], *, shell: bool) -> int:
        spawned.append((argv, shell))
        return 777

    launcher = ToolLauncher(spawn_fn=fake_popen)
    result = launcher.launch_tool(
        tool_id="ltspice",
        executable="/opt/ltspice/ltspice",
        file_path=Path("/tmp/sim.asc"),
        mode="resume",
        adapter=None,
    )
    assert result.action == "launched_direct"
    assert result.pid == 777
    assert spawned == [(["/opt/ltspice/ltspice", "/tmp/sim.asc"], False)]


def test_launch_blank_mode_omits_last_file() -> None:
    spawned: list[list[str]] = []

    def fake_popen(argv: list[str], *, shell: bool) -> int:
        assert shell is False
        spawned.append(argv)
        return 888

    launcher = ToolLauncher(spawn_fn=fake_popen)
    result = launcher.launch_tool(
        tool_id="ltspice",
        executable="/opt/ltspice/ltspice",
        file_path=Path("/tmp/sim.asc"),
        mode="blank",
        adapter=None,
    )
    assert result.pid == 888
    assert spawned == [["/opt/ltspice/ltspice"]]
