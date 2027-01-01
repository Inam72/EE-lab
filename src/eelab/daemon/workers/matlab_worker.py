"""Offline MATLAB Engine wrapper with explicit unavailable error."""

from __future__ import annotations

import importlib.util


class MatlabUnavailableError(RuntimeError):
    """Raised when matlab.engine is not installed in this environment."""


class MatlabEngineWorker:
    """Wraps matlab.engine without crashing daemon startup when MATLAB is absent."""

    @property
    def available(self) -> bool:
        return (
            importlib.util.find_spec("matlab") is not None
            and importlib.util.find_spec("matlab.engine") is not None
        )

    def start(self) -> None:
        if not self.available:
            raise MatlabUnavailableError("matlab.engine is not installed on this machine")
