"""Stage lifecycle state machine and cancellation-vs-completion contract (PROTECTED)."""

from __future__ import annotations

from enum import StrEnum


class StageState(StrEnum):
    """Canonical stage execution states."""

    IDLE = "IDLE"
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    CANCELLED_REQUESTED = "CANCELLED_REQUESTED"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    CRASHED = "CRASHED"


_ALLOWED_TRANSITIONS: dict[StageState, frozenset[StageState]] = {
    StageState.IDLE: frozenset({StageState.QUEUED, StageState.RUNNING}),
    StageState.QUEUED: frozenset({StageState.RUNNING, StageState.CANCELLED}),
    StageState.RUNNING: frozenset(
        {
            StageState.CANCELLED_REQUESTED,
            StageState.SUCCEEDED,
            StageState.FAILED,
            StageState.CRASHED,
        }
    ),
    StageState.CANCELLED_REQUESTED: frozenset(
        {
            StageState.SUCCEEDED,
            StageState.CANCELLED,
            StageState.CRASHED,
        }
    ),
    StageState.SUCCEEDED: frozenset({StageState.QUEUED, StageState.RUNNING}),
    StageState.FAILED: frozenset({StageState.QUEUED, StageState.RUNNING}),
    StageState.CANCELLED: frozenset({StageState.QUEUED, StageState.RUNNING}),
    StageState.CRASHED: frozenset({StageState.QUEUED, StageState.RUNNING}),
}


class InvalidTransitionError(ValueError):
    """Raised on an illegal stage state transition."""


def transition(current: StageState, target: StageState) -> StageState:
    """Validate and return the next StageState."""
    allowed = _ALLOWED_TRANSITIONS[current]
    if target not in allowed:
        raise InvalidTransitionError(f"Illegal transition: {current.value} -> {target.value}")
    return target


def resolve_completion(current: StageState, exit_code: int) -> StageState:
    """Resolve final state for cancellation-vs-completion race.

    Contract:
    - Exit 0 during CANCELLED_REQUESTED -> SUCCEEDED (generation committed).
    - Non-zero exit during CANCELLED_REQUESTED -> CANCELLED.
    - Exit 0 during RUNNING -> SUCCEEDED.
    - Non-zero exit during RUNNING -> FAILED.
    """
    if current == StageState.CANCELLED_REQUESTED:
        return StageState.SUCCEEDED if exit_code == 0 else StageState.CANCELLED
    if current == StageState.RUNNING:
        return StageState.SUCCEEDED if exit_code == 0 else StageState.FAILED
    raise InvalidTransitionError(f"Cannot resolve completion from state {current.value}")
