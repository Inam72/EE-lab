"""In-memory serial port lease coordinator (used alongside daemon.db leases)."""

from __future__ import annotations

import threading


class SerialLeaseManager:
    """Exclusive COM/serial port lease tracking for tools (e.g. COM11 -> arduino)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._holders: dict[str, str] = {}

    def lease(self, port: str, tool: str) -> bool:
        key = port.upper()
        with self._lock:
            current = self._holders.get(key)
            if current is not None and current != tool:
                return False
            self._holders[key] = tool
            return True

    def release(self, port: str, tool: str | None = None) -> bool:
        key = port.upper()
        with self._lock:
            current = self._holders.get(key)
            if current is None:
                return False
            if tool is not None and current != tool:
                return False
            del self._holders[key]
            return True

    def holder(self, port: str) -> str | None:
        with self._lock:
            return self._holders.get(port.upper())
