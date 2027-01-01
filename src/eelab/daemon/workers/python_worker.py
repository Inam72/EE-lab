"""Stdio pipe Python warm worker contract (30-min idle timeout, cancel signal)."""

from __future__ import annotations

import logging
import threading

log = logging.getLogger(__name__)

DEFAULT_IDLE_TIMEOUT_S = 1800.0  # 30 minutes
PRELOAD_MODULES: tuple[str, ...] = ("numpy", "scipy", "pint", "sympy", "spicelib")


class PythonWarmWorker:
    """Manages an optional preloaded Python worker communicating over stdio pipes."""

    def __init__(self, idle_timeout_s: float = DEFAULT_IDLE_TIMEOUT_S) -> None:
        self._idle_timeout_s = idle_timeout_s
        self._cancel_event = threading.Event()
        self._running = False

    @property
    def idle_timeout_s(self) -> float:
        return self._idle_timeout_s

    @property
    def is_running(self) -> bool:
        return self._running

    def cancel(self) -> None:
        """Signal cooperative cancellation to the worker pipe."""
        self._cancel_event.set()
        log.info("Warm worker cancel signal raised")
