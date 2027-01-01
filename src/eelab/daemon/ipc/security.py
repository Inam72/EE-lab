"""Named-pipe DACL and SID security helpers (PROTECTED).

Security honesty (C10):
- Windows pipe DACL restricts access to the current-user SID and uses
  FILE_FLAG_FIRST_PIPE_INSTANCE to prevent squatting by another user.
- Same-user processes are NOT contained or authenticated by this DACL.
- On POSIX (development/testing only), AF_UNIX sockets use mode 0o600.
"""

from __future__ import annotations

import getpass
import re

PIPE_ACCESS_DUPLEX = 0x00000003
FILE_FLAG_FIRST_PIPE_INSTANCE = 0x00080000
PIPE_TYPE_BYTE = 0x00000000
PIPE_READMODE_BYTE = 0x00000000
PIPE_WAIT = 0x00000000
PIPE_REJECT_REMOTE_CLIENTS = 0x00000008

PIPE_DACL_REQUIRED_SIDS = "current_user_only"

_SAFE_USER_RE = re.compile(r"[^A-Za-z0-9._-]")


def sanitize_username(username: str | None = None) -> str:
    """Normalize username for safe inclusion in the named-pipe path."""
    raw = username if username is not None else getpass.getuser()
    cleaned = _SAFE_USER_RE.sub("_", raw)
    if not cleaned:
        raise ValueError("Username cannot be empty after sanitization")
    return cleaned


def build_pipe_name(username: str | None = None) -> str:
    r"""Return canonical Windows named-pipe path: \\.\pipe\eelab-{user}."""
    user = sanitize_username(username)
    return rf"\\.\pipe\eelab-{user}"


def build_pipe_sddl(user_sid: str) -> str:
    """Build protected DACL SDDL granting full access to current user SID only."""
    if not user_sid.startswith("S-1-"):
        raise ValueError(f"Invalid Windows SID format: {user_sid!r}")
    return f"D:P(A;;GA;;;{user_sid})"


def verify_pipe_security_spec(sddl: str, first_instance_flag: int) -> bool:
    """Verify pipe security spec matches protected current-user-only contract."""
    if (first_instance_flag & FILE_FLAG_FIRST_PIPE_INSTANCE) == 0:
        return False
    if not sddl.startswith("D:P("):
        return False
    return not (";WD)" in sddl or ";AU)" in sddl or ";BU)" in sddl)
