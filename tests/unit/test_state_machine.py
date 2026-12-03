"""Acceptance tests for the task state machine (written before implementation)."""

import pytest

from skyops.domain.ids import new_task_id
from skyops.domain.state_machine import (
    InvalidTransition,
    TaskState,
    TaskStateMachine,
    Transition,
)

pytestmark = pytest.mark.unit


def _machine() -> TaskStateMachine:
    return TaskStateMachine(task_id=new_task_id())


def test_starts_in_intake_with_version_zero() -> None:
    sm = _machine()
    assert sm.current == TaskState.INTAKE
    assert sm.version == 0
    assert sm.history == ()


def test_happy_path_reaches_succeeded() -> None:
    sm = _machine()
    for target in (
        TaskState.EVIDENCE_COLLECTING,
        TaskState.DIAGNOSING,
        TaskState.PLANNING,
        TaskState.VALIDATING,
        TaskState.WAITING_APPROVAL,
        TaskState.EXECUTING,
        TaskState.VERIFYING,
        TaskState.SUCCEEDED,
    ):
        sm.transition(target, actor="system")
    assert sm.current == TaskState.SUCCEEDED
    assert sm.version == 8
    assert len(sm.history) == 8


def test_illegal_transition_is_rejected_and_records_nothing() -> None:
    sm = _machine()
    before = sm.version
    with pytest.raises(InvalidTransition) as exc:
        sm.transition(TaskState.EXECUTING, actor="system")
    assert exc.value.source == TaskState.INTAKE
    assert exc.value.target == TaskState.EXECUTING
    assert sm.version == before
    assert sm.history == ()


def test_terminal_states_accept_no_further_transitions() -> None:
    sm = _machine()
    sm.transition(TaskState.CANCELLING, actor="user")
    sm.transition(TaskState.CANCELLED, actor="system")
    with pytest.raises(InvalidTransition):
        sm.transition(TaskState.INTAKE, actor="user")
    assert sm.current == TaskState.CANCELLED


def test_expected_version_mismatch_is_rejected() -> None:
    sm = _machine()
    with pytest.raises(InvalidTransition):
        sm.transition(
            TaskState.EVIDENCE_COLLECTING,
            actor="system",
            expected_version=99,
        )
    assert sm.version == 0


def test_clarification_round_trip() -> None:
    sm = _machine()
    sm.transition(TaskState.CLARIFYING, actor="system")
    sm.transition(TaskState.EVIDENCE_COLLECTING, actor="user", note="clarified")
    assert sm.current == TaskState.EVIDENCE_COLLECTING


def test_manual_review_can_resume_or_fail() -> None:
    sm = _machine()
    sm.transition(TaskState.EVIDENCE_COLLECTING, actor="system")
    sm.transition(TaskState.MANUAL_REVIEW, actor="system", note="low evidence")
    sm.transition(TaskState.EVIDENCE_COLLECTING, actor="operator", note="evidence added")
    sm.transition(TaskState.MANUAL_REVIEW, actor="system")
    sm.transition(TaskState.FAILED, actor="reviewer")
    assert sm.current == TaskState.FAILED


def test_history_is_immutable_and_complete() -> None:
    sm = _machine()
    sm.transition(TaskState.CLARIFYING, actor="system")
    sm.transition(TaskState.EVIDENCE_COLLECTING, actor="user")
    first, second = sm.history
    assert first == Transition(
        source=TaskState.INTAKE,
        target=TaskState.CLARIFYING,
        actor="system",
        note=None,
        version=1,
    )
    assert second.source == TaskState.CLARIFYING
    assert second.version == 2
    with pytest.raises((AttributeError, TypeError)):
        sm.history.append(second)  # type: ignore[attr-defined]


def test_restore_replays_history_and_validates_it() -> None:
    sm = _machine()
    sm.transition(TaskState.CLARIFYING, actor="system")
    sm.transition(TaskState.EVIDENCE_COLLECTING, actor="user")
    restored = TaskStateMachine.restore(new_task_id(), list(sm.history))
    assert restored.current == sm.current
    assert restored.version == sm.version

    with pytest.raises(InvalidTransition):
        TaskStateMachine.restore(
            new_task_id(),
            [
                Transition(TaskState.INTAKE, TaskState.CLARIFYING, "system", None, 1),
                Transition(TaskState.PLANNING, TaskState.SUCCEEDED, "system", None, 2),
            ],
        )


def test_can_transition_query_does_not_mutate() -> None:
    sm = _machine()
    assert sm.can(TaskState.CLARIFYING) is True
    assert sm.can(TaskState.PLANNING) is False
    assert sm.version == 0


def test_task_ids_are_prefixed_and_unique() -> None:
    a, b = new_task_id(), new_task_id()
    assert a.startswith("task_") and b.startswith("task_")
    assert a != b
