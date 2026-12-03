"""Task service: the one place that drives state transitions and side effects.

Rules
-----
* Every state change goes through ``TaskStateMachine`` and is persisted in the
  same transaction as its event, so the DB can never hold an illegal state.
* ``execute_task`` drives persistent HTTP tasks directly through this service.
  The independent LangGraph checkpoint example lives in ``runtime/graph.py``;
  it does not replace this HTTP execution path.
* ``OUTCOME_UNKNOWN`` from the simulator routes to ``MANUAL_REVIEW`` rather than
  being retried or reported as success.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from skyops.db.models import EvidenceRecord, IdempotencyRecord, TaskEventRecord, TaskRecord
from skyops.demo.fixtures import find_asset
from skyops.domain.grants import GrantError
from skyops.domain.ids import new_event_id, new_evidence_id
from skyops.domain.state_machine import InvalidTransition, TaskState, TaskStateMachine
from skyops.services.approval_service import ApprovalService
from skyops.simulation.faults import FaultProfile
from skyops.simulation.simulator import Simulator


class ServiceError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class Verification:
    verified: bool
    reasons: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {"verified": self.verified, "reasons": list(self.reasons)}


@dataclass(frozen=True)
class ExecuteResult:
    task_id: str
    state: str
    version: int
    evidence_ids: tuple[str, ...]
    verification: Verification

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "state": self.state,
            "version": self.version,
            "evidence_ids": list(self.evidence_ids),
            "verification": self.verification.to_dict(),
        }


def _request_hash(payload: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


class TaskService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self._rebuild_machines: dict[str, TaskStateMachine] = {}

    # ------------------------------------------------------------- helpers
    async def _get_task(self, task_id: str) -> TaskRecord:
        record = await self.session.scalar(
            select(TaskRecord)
            .options(selectinload(TaskRecord.events), selectinload(TaskRecord.evidence))
            .where(TaskRecord.task_id == task_id)
        )
        if record is None:
            raise ServiceError("NOT_FOUND", f"task {task_id} not found", 404)
        return record

    async def _machine_for(self, record: TaskRecord) -> TaskStateMachine:
        events = await self.session.scalars(
            select(TaskEventRecord)
            .where(
                TaskEventRecord.task_id == record.task_id,
                TaskEventRecord.event_type == "state_changed",
            )
            .order_by(TaskEventRecord.seq)
        )
        machine = TaskStateMachine(record.task_id)
        for event in events:
            machine.transition(
                TaskState(event.payload["to"]), actor=event.actor, note=event.payload.get("note")
            )
        if machine.current.value != record.state or machine.version != record.version:
            raise ServiceError(
                "INTERNAL_ERROR",
                f"persisted state {record.state}/{record.version} disagrees with history "
                f"{machine.current.value}/{machine.version}",
                500,
            )
        return machine

    async def _append_event(
        self, record: TaskRecord, event_type: str, actor: str, payload: dict[str, Any]
    ) -> None:
        last_seq = await self.session.scalar(
            select(TaskEventRecord.seq)
            .where(TaskEventRecord.task_id == record.task_id)
            .order_by(TaskEventRecord.seq.desc())
            .limit(1)
        )
        record.events.append(
            TaskEventRecord(
                event_id=new_event_id(),
                seq=(last_seq or 0) + 1,
                event_type=event_type,
                actor=actor,
                payload=payload,
            )
        )

    async def _transition(
        self,
        record: TaskRecord,
        machine: TaskStateMachine,
        target: TaskState,
        *,
        actor: str,
        note: str | None = None,
    ) -> None:
        try:
            transition = machine.transition(target, actor=actor, note=note)
        except InvalidTransition as exc:
            raise ServiceError("CONFLICT", str(exc), 409) from exc
        record.state = target.value
        record.version = transition.version
        await self._append_event(
            record,
            "state_changed",
            actor,
            {"from": transition.source.value, "to": target.value, "note": note},
        )

    # -------------------------------------------------------------- create
    async def create_task(self, payload: dict[str, Any]) -> tuple[TaskRecord, bool]:
        asset = find_asset(payload["asset_id"])
        if asset is None:
            raise ServiceError("VALIDATION_ERROR", f"unknown asset {payload['asset_id']}", 422)

        key = payload["idempotency_key"]
        request_hash = _request_hash(payload)
        existing = await self.session.get(IdempotencyRecord, key)
        if existing is not None:
            if existing.request_hash != request_hash:
                raise ServiceError(
                    "CONFLICT", "idempotency key reused with a different payload", 409
                )
            assert existing.task_id is not None
            return await self._get_task(existing.task_id), False
        record = TaskRecord(
            requester_id=payload["requester_id"],
            asset_id=payload["asset_id"],
            goal=payload["goal"],
            state=TaskState.INTAKE.value,
            version=0,
            events=[],
        )
        try:
            self.session.add(record)
            await self.session.flush()
            record.idempotency = IdempotencyRecord(
                idempotency_key=key, task_id=record.task_id, request_hash=request_hash
            )
            await self._append_event(
                record,
                "task_created",
                payload["requester_id"],
                {"asset_id": payload["asset_id"], "goal": payload["goal"]},
            )
            await self.session.commit()
        except IntegrityError as exc:
            # Another request won the same idempotency key. Roll back this
            # transaction and return the already-committed task, never a duplicate.
            await self.session.rollback()
            existing = await self.session.get(IdempotencyRecord, key)
            if existing is None:
                raise
            if existing.request_hash != request_hash:
                raise ServiceError(
                    "CONFLICT", "idempotency key reused with a different payload", 409
                ) from exc
            assert existing.task_id is not None
            return await self._get_task(existing.task_id), False
        return record, True

    # ---------------------------------------------------------------- read
    async def get_task(self, task_id: str) -> TaskRecord:
        return await self._get_task(task_id)

    async def list_events(self, task_id: str) -> list[TaskEventRecord]:
        record = await self._get_task(task_id)
        return list(record.events)

    # -------------------------------------------------------------- cancel
    async def cancel(self, task_id: str, actor: str = "user") -> TaskRecord:
        record = await self._get_task(task_id)
        machine = await self._machine_for(record)
        await self._transition(record, machine, TaskState.CANCELLING, actor=actor)
        await self._transition(record, machine, TaskState.CANCELLED, actor="system")
        await self.session.commit()
        return record

    # ------------------------------------------------------------- execute
    async def execute(
        self,
        task_id: str,
        *,
        fault: str | None = None,
        actor: str = "system",
        approval_id: str | None = None,
    ) -> ExecuteResult:
        record = await self._get_task(task_id)
        machine = await self._machine_for(record)

        if record.state == TaskState.WAITING_APPROVAL.value:
            try:
                return await self._execute_approved(record, machine, approval_id=approval_id)
            except Exception:
                # The approved grant, task state and events share one transaction.
                # Direct callers and the FastAPI request lifecycle both roll back
                # cleanly instead of consuming a grant without executing the task.
                await self.session.rollback()
                raise

        asset = find_asset(record.asset_id)
        assert asset is not None

        # 1. Intake -> evidence collection
        await self._transition(record, machine, TaskState.EVIDENCE_COLLECTING, actor=actor)

        # 2. Collect evidence from the simulator (deterministic, in-memory)
        sim = Simulator()
        sim.reset()
        sim.set_faults(FaultProfile(**({fault: True} if fault else {})))
        sim.takeoff(task_id)
        tx, ty = float(asset["position"]["x"]), float(asset["position"]["y"])
        fly = sim.fly_to(task_id, tx, ty, 20.0)
        if not fly.accepted and fly.reason == "OUTCOME_UNKNOWN":
            await self._transition(
                record,
                machine,
                TaskState.MANUAL_REVIEW,
                actor="system",
                note="simulator outcome unknown; reconciliation required",
            )
            await self.session.commit()
            return ExecuteResult(
                task_id, record.state, record.version, (), Verification(False, ("outcome_unknown",))
            )
        if not fly.accepted:
            await self._transition(
                record,
                machine,
                TaskState.MANUAL_REVIEW,
                actor="system",
                note=f"route rejected: {fly.reason}",
            )
            await self.session.commit()
            return ExecuteResult(
                task_id,
                record.state,
                record.version,
                (),
                Verification(False, (fly.reason or "rejected",)),
            )
        sim.capture(task_id, "cam-main")

        evidence_ids: list[str] = []
        for ev in sim.evidence:
            row = EvidenceRecord(
                evidence_id=new_evidence_id(),
                task_id=task_id,
                kind="simulated_capture",
                content_sha256=ev.content_sha256,
                source="simulator",
                confidence=1.0,
                x=ev.position[0],
                y=ev.position[1],
                z=ev.position[2],
                observed_at_tick=ev.captured_at_tick,
            )
            self.session.add(row)
            evidence_ids.append(row.evidence_id)
            await self._append_event(
                record,
                "evidence_recorded",
                "system",
                {"evidence_id": row.evidence_id, "sha256": ev.content_sha256},
            )

        # 3. Diagnose -> plan -> validate (deterministic placeholders for Step 4)
        await self._transition(record, machine, TaskState.DIAGNOSING, actor=actor)
        await self._transition(record, machine, TaskState.PLANNING, actor=actor)
        await self._transition(record, machine, TaskState.VALIDATING, actor=actor)
        await self._transition(record, machine, TaskState.WAITING_APPROVAL, actor=actor)

        # 4. Stop at the approval boundary. No grant is fabricated by the executor.
        await self._append_event(record, "approval_required", "system", {"task_id": task_id})
        await self.session.commit()
        return ExecuteResult(
            task_id,
            record.state,
            record.version,
            tuple(evidence_ids),
            Verification(False, ("approval_required",)),
        )

    async def _execute_approved(
        self,
        record: TaskRecord,
        machine: TaskStateMachine,
        *,
        approval_id: str | None,
    ) -> ExecuteResult:
        if approval_id is None:
            raise ServiceError("APPROVAL_REQUIRED", "an approved approval_id is required", 409)
        intent = {
            "task_id": record.task_id,
            "asset_id": record.asset_id,
            "goal": record.goal,
            "route_version": 1,
        }
        try:
            grant = await ApprovalService(self.session).issue_and_claim(
                approval_id, task_id=record.task_id, current_intent=intent, commit=False
            )
        except GrantError as exc:
            raise ServiceError(exc.code, exc.message, 409) from exc
        await self._append_event(
            record,
            "grant_claimed",
            "system",
            {"approval_id": approval_id, "grant_id": grant.grant_id},
        )
        await self._transition(record, machine, TaskState.EXECUTING, actor="system")

        sim = Simulator()
        sim.reset()
        sim.takeoff(record.task_id)
        home = sim.return_home(record.task_id)
        await self._transition(record, machine, TaskState.VERIFYING, actor="system")
        reasons: list[str] = []
        if not home.accepted:
            reasons.append(home.reason or "return_home_rejected")
        if sim.state.status != "IDLE":
            reasons.append("drone_not_idle")
        evidence_ids = tuple(row.evidence_id for row in record.evidence)
        if not evidence_ids:
            reasons.append("no_evidence")
        verification = Verification(not reasons, tuple(reasons))
        if verification.verified:
            await self._transition(record, machine, TaskState.SUCCEEDED, actor="system")
        else:
            await self._transition(
                record,
                machine,
                TaskState.MANUAL_REVIEW,
                actor="system",
                note=";".join(reasons),
            )
        # Commit the claimed grant, task state and all events atomically.
        await self.session.commit()
        return ExecuteResult(
            record.task_id, record.state, record.version, evidence_ids, verification
        )
