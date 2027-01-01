import pytest

from eelab.daemon.scheduler.state_machine import (
    InvalidTransitionError,
    StageState,
    resolve_completion,
    transition,
)


def test_normal_lifecycle_transitions() -> None:
    s = StageState.IDLE
    s = transition(s, StageState.QUEUED)
    s = transition(s, StageState.RUNNING)
    s = transition(s, StageState.SUCCEEDED)
    assert s == StageState.SUCCEEDED


def test_invalid_transition_raises() -> None:
    with pytest.raises(InvalidTransitionError):
        transition(StageState.IDLE, StageState.SUCCEEDED)


def test_cancellation_vs_completion_contract() -> None:
    # Exit 0 during CANCELLED_REQUESTED -> SUCCEEDED (commit generation)
    assert resolve_completion(StageState.CANCELLED_REQUESTED, exit_code=0) == StageState.SUCCEEDED
    # Non-0 during CANCELLED_REQUESTED -> CANCELLED
    assert resolve_completion(StageState.CANCELLED_REQUESTED, exit_code=1) == StageState.CANCELLED
    assert resolve_completion(StageState.CANCELLED_REQUESTED, exit_code=-9) == StageState.CANCELLED
    # Normal running completion
    assert resolve_completion(StageState.RUNNING, exit_code=0) == StageState.SUCCEEDED
    assert resolve_completion(StageState.RUNNING, exit_code=2) == StageState.FAILED
