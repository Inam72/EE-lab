"""Plugin capability deterrence checks (C10: deterrence, NOT a sandbox).

Python audit hooks and capability checks deter accidental overreach and log
`security_violation` events. Same-user processes are NOT contained or isolated.
"""

from __future__ import annotations

import fnmatch
import logging
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)


class SecurityViolationError(PermissionError):
    """Raised when a plugin operation exceeds its declared capability policy."""


@dataclass(frozen=True)
class CapabilityPolicy:
    """Declared capabilities for a plugin integration.py module."""

    allowed_globs: tuple[str, ...] = ()
    allow_network: bool = False
    allowed_executables: tuple[str, ...] = ()


def _record_violation(
    violations: list[dict[str, str]] | None, action: str, target: str
) -> None:
    log.warning("security_violation: action=%s target=%s", action, target)
    if violations is not None:
        violations.append({"kind": "security_violation", "action": action, "target": target})


def check_open_allowed(
    path: Path | str,
    policy: CapabilityPolicy,
    violations: list[dict[str, str]] | None = None,
) -> None:
    target = str(path)
    if not any(fnmatch.fnmatch(target, pattern) for pattern in policy.allowed_globs):
        _record_violation(violations, "open", target)
        raise SecurityViolationError(f"open() denied outside declared globs: {target}")


def check_socket_allowed(
    host: str,
    policy: CapabilityPolicy,
    violations: list[dict[str, str]] | None = None,
) -> None:
    if not policy.allow_network:
        _record_violation(violations, "socket.connect", host)
        raise SecurityViolationError(f"network socket denied by policy: {host}")


def check_subprocess_allowed(
    executable: str,
    policy: CapabilityPolicy,
    violations: list[dict[str, str]] | None = None,
) -> None:
    exe_name = Path(executable).name
    if executable not in policy.allowed_executables and exe_name not in policy.allowed_executables:
        _record_violation(violations, "subprocess", executable)
        raise SecurityViolationError(f"undeclared subprocess denied: {executable}")


def install_plugin_audit_hook(
    policy: CapabilityPolicy,
    violations: list[dict[str, str]] | None = None,
) -> None:
    """Register a deterrence audit hook on sys.addaudithook (not a sandbox)."""

    def _hook(event: str, args: Sequence[object]) -> None:
        if event == "open" and args:
            path_arg = args[0]
            if isinstance(path_arg, (str, Path)):
                check_open_allowed(path_arg, policy, violations)
        elif event == "socket.connect":
            target = str(args[1]) if len(args) > 1 else "unknown"
            check_socket_allowed(target, policy, violations)
        elif event == "subprocess.Popen" and args:
            exe = str(args[0])
            check_subprocess_allowed(exe, policy, violations)

    sys.addaudithook(_hook)
