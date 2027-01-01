from pathlib import Path

import pytest

from eelab.adapters.capability import (
    CapabilityPolicy,
    SecurityViolationError,
    check_open_allowed,
    check_socket_allowed,
    check_subprocess_allowed,
)


def test_step0_capability_enforcement_logs_violations(tmp_path: Path) -> None:
    violations: list[dict[str, str]] = []
    policy = CapabilityPolicy(
        allowed_globs=(str(tmp_path / "*.asc"),),
        allow_network=False,
        allowed_executables=("ltspice",),
    )

    # Allowed open
    check_open_allowed(tmp_path / "rc.asc", policy, violations)
    assert violations == []

    # Open outside declared globs -> blocked + logged
    with pytest.raises(SecurityViolationError):
        check_open_allowed(tmp_path / "secret.env", policy, violations)
    assert violations[-1]["kind"] == "security_violation"

    # Socket connect -> blocked + logged
    with pytest.raises(SecurityViolationError):
        check_socket_allowed("example.com", policy, violations)
    assert violations[-1]["kind"] == "security_violation"

    # Undeclared subprocess -> blocked + logged
    with pytest.raises(SecurityViolationError):
        check_subprocess_allowed("curl", policy, violations)
    assert violations[-1]["kind"] == "security_violation"
