"""Process containment contracts and deterrence hooks (PROTECTED).

Security honesty (C10):
- Win32 Job Objects with KILL_ON_JOB_CLOSE and without BREAKAWAY_OK enforce
  subprocess-tree lifetime tied to the daemon on Windows.
- Python audit hooks are DETERRENCE only, NOT a sandbox. Same-user processes
  are NOT contained by audit hooks.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Sequence

log = logging.getLogger(__name__)

# Win32 JOBOBJECT_EXTENDED_LIMIT_INFORMATION flags
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
JOB_OBJECT_LIMIT_BREAKAWAY_OK = 0x00000800
JOB_OBJECT_LIMIT_SILENT_BREAKAWAY_OK = 0x00001000
JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION = 0x00000400

_AUDIT_HOOK_INSTALLED = False


def build_job_object_limit_flags() -> int:
    """Return required Job Object limit flags: KILL_ON_JOB_CLOSE, no breakaway."""
    return JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION


def verify_job_object_flags(flags: int) -> bool:
    """Verify Job Object flags kill on close and forbid breakaway."""
    if (flags & JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE) == 0:
        return False
    if (flags & JOB_OBJECT_LIMIT_BREAKAWAY_OK) != 0:
        return False
    return (flags & JOB_OBJECT_LIMIT_SILENT_BREAKAWAY_OK) == 0


def install_deterrence_audit_hook(blocked_events: Sequence[str] = ()) -> None:
    """Install a lightweight Python audit hook for deterrence logging only (not a sandbox)."""
    global _AUDIT_HOOK_INSTALLED
    if _AUDIT_HOOK_INSTALLED:
        return
    blocked = frozenset(blocked_events)

    def _hook(event: str, args: tuple[object, ...]) -> None:
        if event in blocked:
            log.warning("Audit deterrence hook flagged event %s (%r)", event, args[:2])
            raise PermissionError(f"Blocked by deterrence audit hook: {event}")

    sys.addaudithook(_hook)
    _AUDIT_HOOK_INSTALLED = True
