from eelab.daemon.ipc.security import (
    FILE_FLAG_FIRST_PIPE_INSTANCE,
    PIPE_DACL_REQUIRED_SIDS,
    build_pipe_name,
    build_pipe_sddl,
    verify_pipe_security_spec,
)


def test_step0_pipe_name_and_dacl_spec() -> None:
    pipe_name = build_pipe_name("alice")
    assert pipe_name == r"\\.\pipe\eelab-alice"
    assert FILE_FLAG_FIRST_PIPE_INSTANCE == 0x00080000
    sddl = build_pipe_sddl("S-1-5-21-1000-2000-3000-1001")
    assert "D:P(" in sddl
    assert "S-1-5-21-1000-2000-3000-1001" in sddl
    # Must not grant Everyone (WD) or Authenticated Users (AU)
    assert ";WD)" not in sddl
    assert ";AU)" not in sddl
    assert PIPE_DACL_REQUIRED_SIDS == "current_user_only"
    assert verify_pipe_security_spec(sddl, first_instance_flag=FILE_FLAG_FIRST_PIPE_INSTANCE)
