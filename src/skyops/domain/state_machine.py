"""任务状态机。

后续步骤需要关注的技术性质：

* 迁移规则集中在数据表中，不散落在大量 ``if`` 分支里。
* 每次迁移都有版本号，调用方可传入 ``expected_version`` 做乐观并发控制。
* 历史由不可变的 ``Transition`` 记录组成，可重放并重建状态。
* 终态默认不再接受新的迁移。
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

# 源状态 -> 允许的目标状态，对应 docs/architecture/runtime.md。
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

# 每个状态都必须出现在表中，导入时即可发现拼写错误。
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

    # ---------------------------------------------------------------- 查询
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

    # ------------------------------------------------------------- 命令操作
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

    # -------------------------------------------------------------- 状态恢复
    @classmethod
    def restore(cls, task_id: str, history: list[Transition]) -> TaskStateMachine:
        """通过重放已验证的历史记录重建状态机。"""
        machine = cls(task_id)
        for record in history:
            machine.transition(record.target, actor=record.actor, note=record.note)
        return machine
