from eelab.daemon.lifecycle.sandbox import (
    JOB_OBJECT_LIMIT_BREAKAWAY_OK,
    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    build_job_object_limit_flags,
    verify_job_object_flags,
)
from eelab.daemon.scheduler.spawn import (
    CREATE_SUSPENDED,
    SPAWN_ORDER,
    exclude_job_handle_from_inherit_list,
)


def test_step0_job_object_flags() -> None:
    flags = build_job_object_limit_flags()
    assert (flags & JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE) != 0
    assert (flags & JOB_OBJECT_LIMIT_BREAKAWAY_OK) == 0
    assert verify_job_object_flags(flags)


def test_step0_spawn_sequence_and_handle_exclusion() -> None:
    assert CREATE_SUSPENDED == 0x00000004
    assert SPAWN_ORDER == (
        "CreateProcess(CREATE_SUSPENDED)",
        "AssignProcessToJobObject",
        "ResumeThread",
    )
    filtered = exclude_job_handle_from_inherit_list([10, 20, 30], job_handle=20)
    assert filtered == (10, 30)
