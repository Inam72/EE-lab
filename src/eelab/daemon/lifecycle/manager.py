"""Tool lifecycle manager delegating probes/focus/launch to LifecycleAdapter."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from eelab.shared.adapters.protocols import LifecycleAdapter


@dataclass(frozen=True)
class LifecycleProfile:
    """Per-tool lifecycle behavior configuration."""

    tool_name: str
    executable_hint: str | None = None
    graceful_timeout_s: float = 5.0


class LifecycleManager:
    """Coordinates tool probes, focus, and launch via Bit 4 LifecycleAdapter."""

    def __init__(self, adapter: LifecycleAdapter | None = None) -> None:
        self._adapter = adapter
        self._profiles: dict[str, LifecycleProfile] = {}

    def register_profile(self, profile: LifecycleProfile) -> None:
        self._profiles[profile.tool_name] = profile

    def get_profile(self, tool_name: str) -> LifecycleProfile | None:
        return self._profiles.get(tool_name)

    def is_running(self, tool_name: str) -> bool:
        if self._adapter is None:
            return False
        return self._adapter.is_running(tool_name)

    def find_window(self, tool_name: str) -> int | None:
        if self._adapter is None:
            return None
        return self._adapter.find_window(tool_name)

    def focus(self, tool_name: str) -> bool:
        if self._adapter is None:
            return False
        return self._adapter.focus(tool_name)

    def launch(self, tool_name: str, args: Sequence[str] = ()) -> int | None:
        if self._adapter is None:
            return None
        return self._adapter.launch(tool_name, args)
