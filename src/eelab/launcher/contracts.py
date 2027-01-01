"""Consumer-side protocols and data contracts for Bit 2 Launcher UI.

Bit 1 (daemon IPC) and Bit 4 (adapter lifecycle) are owned separately.
These dataclasses and Protocols define the exact boundary Bit 2 consumes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Protocol

BadgeState = Literal["fresh", "stale", "failed", "never", "unknown"]
LaunchMode = Literal["resume", "blank", "elevated"]
ThemeMode = Literal["dark", "light"]


@dataclass(frozen=True, slots=True)
class BadgeUpdate:
    """Status update for a single project pipeline stage."""

    project_id: str
    stage_name: str
    state: BadgeState
    detail: str = ""


@dataclass(frozen=True, slots=True)
class IpcMessage:
    """Structured response envelope returned by DaemonIpcClient."""

    ok: bool
    message_type: str
    payload: dict[str, object] = field(default_factory=dict)
    error: str | None = None


class AdapterLifecycle(Protocol):
    """Bit 4 adapter lifecycle interface consumed by the launcher."""

    def is_running(self) -> bool:
        """Return True if the target tool process is currently running."""
        ...

    def find_window(self) -> int | None:
        """Return the native window handle for the running tool, if found."""
        ...

    def focus(self) -> bool:
        """Bring the running tool window to the foreground."""
        ...

    def launch(self, file_path: Path | None, mode: LaunchMode) -> int:
        """Launch the tool and return its process ID."""
        ...


class IpcTransport(Protocol):
    """Byte-oriented transport for the Windows named pipe IPC client."""

    def send_and_receive(self, payload: bytes, timeout_s: float) -> bytes:
        """Send one framed JSON payload and return the response bytes."""
        ...

    def close(self) -> None:
        """Close the underlying transport handle."""
        ...
