"""Task state machine.

Technical properties that matter for later steps
------------------------------------------------
* The transition table is data, not scattered ``if`` statements.
* Every transition is versioned; callers may pass ``expected_version`` for
  optimistic concurrency control.
* History is an immutable tuple of ``Transition`` records and can be replayed
  to rebuild state (used by restore/recovery tests).
* Terminal states never accept transitions.
"""

from __future__ import annotations

from enum import StrEnum


class TaskState(StrEnum):
    INTAKE = "INTAKE"
    CLARIFYING = "CLARIFYING"
    EVIDENCE_COLLECTING = "EVIDENCE_COLLECTING"
    DIAGNOSING = "DIAGNOSING"
    PLANNING = "PLANNING"
    VALIDATING = "VALIDATING"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    EXECUTING = "EXECUTING"
    VERIFYING = "VERIFYING"
    CANCELLING = "CANCELLING"
    MANUAL_REVIEW = "MANUAL_REVIEW"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


TERMINAL_STATES: frozenset[TaskState] = frozenset(
    {TaskState.SUCCEEDED, TaskState.FAILED, TaskState.CANCELLED}
)

# Source -> allowed targets. Mirrors docs/architecture/runtime.md.
TRANSITIONS: dict[TaskState, frozenset[TaskState]] = {
    TaskState.INTAKE: frozenset(
        {TaskState.CLARIFYING, TaskState.EVIDENCE_COLLECTING, TaskState.CANCELLING}
    ),
    TaskState.CLARIFYING: frozenset({TaskState.EVIDENCE_COLLECTING, TaskState.CANCELLING}),
    TaskState.EVIDENCE_COLLECTING: frozenset(
        {TaskState.DIAGNOSING, TaskState.MANUAL_REVIEW, TaskState.CANCELLING}
    ),
    TaskState.DIAGNOSING: frozenset(
        {TaskState.PLANNING, TaskState.MANUAL_REVIEW, TaskState.CANCELLING}
    ),
    TaskState.PLANNING: frozenset({TaskState.VALIDATING, TaskState.CANCELLING}),
    TaskState.VALIDATING: frozenset(
        {TaskState.WAITING_APPROVAL, TaskState.MANUAL_REVIEW, TaskState.CANCELLING}
    ),
    TaskState.WAITING_APPROVAL: frozenset(
        {TaskState.EXECUTING, TaskState.MANUAL_REVIEW, TaskState.CANCELLING}
    ),
    TaskState.EXECUTING: frozenset(
        {TaskState.VERIFYING, TaskState.MANUAL_REVIEW, TaskState.CANCELLING}
    ),
    TaskState.VERIFYING: frozenset({TaskState.SUCCEEDED, TaskState.MANUAL_REVIEW}),
    TaskState.CANCELLING: frozenset({TaskState.CANCELLED, TaskState.FAILED}),
    TaskState.MANUAL_REVIEW: frozenset({TaskState.EVIDENCE_COLLECTING, TaskState.FAILED}),
    TaskState.SUCCEEDED: frozenset(),
    TaskState.FAILED: frozenset(),
    TaskState.CANCELLED: frozenset(),
}

# Sanity: every state must appear as a key so typos fail at import time.
assert set(TRANSITIONS) == set(TaskState)


class InvalidTransition(Exception):
    def __init__(
        self,
        source: TaskState,
        target: TaskState,
        reason: str,
    ) -> None:
        super().__init__(f"{source} -> {target} rejected: {reason}")
        self.source = source
        self.target = target
        self.reason = reason


class Transition:
    __slots__ = ("source", "target", "actor", "note", "version")

    def __init__(
        self,
        source: TaskState,
        target: TaskState,
        actor: str,
        note: str | None,
        version: int,
    ) -> None:
        self.source = source
        self.target = target
        self.actor = actor
        self.note = note
        self.version = version

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Transition):
            return NotImplemented
        return (
            self.source == other.source
            and self.target == other.target
            and self.actor == other.actor
            and self.note == other.note
            and self.version == other.version
        )

    def __repr__(self) -> str:
        return (
            f"Transition(source={self.source!r}, target={self.target!r}, "
            f"actor={self.actor!r}, note={self.note!r}, version={self.version!r})"
        )


class TaskStateMachine:
    def __init__(self, task_id: str, current: TaskState = TaskState.INTAKE) -> None:
        self.task_id = task_id
        self._current = current
        self._version = 0
        self._history: list[Transition] = []

    # ---------------------------------------------------------------- queries
    @property
    def current(self) -> TaskState:
        return self._current

    @property
    def version(self) -> int:
        return self._version

    @property
    def history(self) -> tuple[Transition, ...]:
        return tuple(self._history)

    def can(self, target: TaskState) -> bool:
        return target in TRANSITIONS[self._current]

    # ------------------------------------------------------------- commands
    def transition(
        self,
        target: TaskState,
        *,
        actor: str,
        note: str | None = None,
        expected_version: int | None = None,
    ) -> Transition:
        if expected_version is not None and expected_version != self._version:
            raise InvalidTransition(
                self._current, target, f"expected version {expected_version}, got {self._version}"
            )
        if not self.can(target):
            reason = "terminal state" if self._current in TERMINAL_STATES else "illegal edge"
            raise InvalidTransition(self._current, target, reason)
        record = Transition(self._current, target, actor, note, self._version + 1)
        self._current = target
        self._version += 1
        self._history.append(record)
        return record

    # -------------------------------------------------------------- restore
    @classmethod
    def restore(cls, task_id: str, history: list[Transition]) -> TaskStateMachine:
        """Rebuild a machine by replaying validated history."""
        machine = cls(task_id)
        for record in history:
            machine.transition(record.target, actor=record.actor, note=record.note)
        return machine
