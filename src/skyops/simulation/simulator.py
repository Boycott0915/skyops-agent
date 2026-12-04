"""支持故障注入的确定性无人机仿真器。

设计规则：
* 不使用随机数、真实时钟或任何 I/O，``tick`` 是唯一时钟。
* 每次状态变化都记录事件，便于比较快照和确定性回放。
* 被拒绝或结果未知的命令不得修改状态，调用方必须先对账，不能盲目重试。
* 回执使用确定性 ID，重复回执可以可靠去重。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

from skyops.simulation.faults import FaultProfile
from skyops.simulation.types import (
    CommandResult,
    DroneState,
    EvidenceRecord,
    MissionCommand,
    NoFlyZone,
    Receipt,
    SimulationSnapshot,
)

DEFAULT_NO_FLY_ZONES: tuple[NoFlyZone, ...] = (
    NoFlyZone("NFZ-1", min_x=50.0, min_y=-50.0, max_x=150.0, max_y=50.0),
    NoFlyZone("NFZ-2", min_x=-200.0, min_y=100.0, max_x=-100.0, max_y=200.0),
)

# 确定性的能耗模型：每 250 米消耗 1% 电量，起飞另计固定消耗。
BATTERY_PCT_PER_METER = 1.0 / 250.0
TAKEOFF_BATTERY_COST_PCT = 2.0


@dataclass
class _Pending:
    receipt: Receipt
    remaining_ticks: int


@dataclass
class Simulator:
    no_fly_zones: tuple[NoFlyZone, ...] = DEFAULT_NO_FLY_ZONES
    faults: FaultProfile = field(default_factory=FaultProfile)
    state: DroneState = field(default_factory=DroneState)
    events: list[str] = field(default_factory=list)
    evidence: list[EvidenceRecord] = field(default_factory=list)
    _tick: int = 0
    _command_seq: int = 0
    _receipt_seq: int = 0
    _evidence_seq: int = 0
    _pending: list[_Pending] = field(default_factory=list)
    _applied_receipt_ids: list[str] = field(default_factory=list)
    _known_command_ids: set[str] = field(default_factory=set)

    # ------------------------------------------------------------------ 初始化
    def reset(self) -> None:
        self.state = DroneState()
        self.events = []
        self.evidence = []
        self._tick = 0
        self._command_seq = 0
        self._receipt_seq = 0
        self._evidence_seq = 0
        self._pending = []
        self._applied_receipt_ids = []
        self._known_command_ids = set()
        self.faults = FaultProfile()

    def set_faults(self, faults: FaultProfile) -> None:
        self.faults = faults

    def set_battery(self, pct: float) -> None:
        if not 0.0 <= pct <= 100.0:
            raise ValueError("battery percentage must be within [0, 100]")
        self.state.battery_pct = pct

    # ------------------------------------------------------------------- ID 生成
    def next_command_id(self) -> str:
        return f"cmd-{self._command_seq + 1:06d}"

    def _new_command_id(self) -> str:
        self._command_seq += 1
        return f"cmd-{self._command_seq:06d}"

    def _new_receipt_id(self, command_id: str) -> str:
        return f"rcpt-{command_id}"

    def _new_evidence_id(self) -> str:
        self._evidence_seq += 1
        return f"ev-{self._evidence_seq:06d}"

    # -------------------------------------------------------------- 状态快照
    def snapshot(self) -> SimulationSnapshot:
        return SimulationSnapshot(
            tick=self._tick,
            drone=self.state.copy(),
            evidence=tuple(self.evidence),
            events=tuple(self.events),
            applied_receipt_ids=tuple(self._applied_receipt_ids),
        )

    def restore(self, snapshot: SimulationSnapshot) -> None:
        self._tick = snapshot.tick
        self.state = snapshot.drone.copy()
        self.evidence = list(snapshot.evidence)
        self.events = list(snapshot.events)
        self._applied_receipt_ids = list(snapshot.applied_receipt_ids)
        self._pending = []
        self._evidence_seq = len(self.evidence)

    # ----------------------------------------------------------------- 时钟
    def tick(self) -> None:
        self._tick += 1
        still_pending: list[_Pending] = []
        for item in self._pending:
            item.remaining_ticks -= 1
            if item.remaining_ticks <= 0:
                self._apply_receipt(item.receipt)
            else:
                still_pending.append(item)
        self._pending = still_pending

    # ------------------------------------------------------------- 回执处理
    def pending_receipts(self) -> list[Receipt]:
        return [item.receipt for item in self._pending]

    def applied_receipts(self) -> int:
        return len(self._applied_receipt_ids)

    def _apply_receipt(self, receipt: Receipt) -> bool:
        if receipt.receipt_id in self._applied_receipt_ids:
            self.events.append(f"duplicate_receipt_ignored:{receipt.receipt_id}")
            return False
        self._applied_receipt_ids.append(receipt.receipt_id)
        self.events.append(f"receipt_applied:{receipt.receipt_id}:result={receipt.result}")
        return True

    # -------------------------------------------------------------- 命令处理
    def _log(self, message: str) -> None:
        self.events.append(f"{self._tick}:{message}")

    def _validate(self, command: MissionCommand) -> str | None:
        if command.kind not in ("takeoff", "fly_to", "capture", "return_home"):
            return "UNKNOWN_COMMAND"
        if command.kind in ("fly_to",):
            for key in ("x", "y", "z"):
                if key not in command.params or not isinstance(command.params[key], int | float):
                    return "INVALID_PARAMS"
        return None

    def _pre_check(self, kind: str) -> str | None:
        if kind == "takeoff":
            if self.state.status != "IDLE":
                return "ALREADY_AIRBORNE"
        elif kind in ("fly_to", "capture"):
            if self.state.status != "AIRBORNE":
                return "NOT_AIRBORNE"
        elif kind == "return_home":
            if self.state.status == "IDLE":
                return "NOT_AIRBORNE"
        return None

    def _battery_check(self, distance_m: float) -> str | None:
        # 简化的确定性模型只检查去程能耗，不模拟真实电池。
        # 它只用于触发 LOW_BATTERY 拒绝路径。
        projected = self.state.battery_pct - distance_m * BATTERY_PCT_PER_METER
        if projected < self.faults.low_battery_threshold_pct:
            return "LOW_BATTERY"
        return None

    def _nfz_check(self, target: tuple[float, float, float]) -> str | None:
        x0, y0, _ = self.state.position
        x1, y1, _ = target
        for zone in self.no_fly_zones:
            if zone.contains(x1, y1):
                return "NO_FLY_ZONE"
            if self._segment_intersects_zone(x0, y0, x1, y1, zone):
                return "NO_FLY_ZONE"
        return None

    @staticmethod
    def _segment_intersects_zone(
        x0: float, y0: float, x1: float, y1: float, zone: NoFlyZone
    ) -> bool:
        # 沿线段采样检查禁飞区；对仿真足够保守，不用于真实地理计算。
        steps = 200
        for i in range(steps + 1):
            t = i / steps
            if zone.contains(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t):
                return True
        return False

    def _consume_fault(self) -> str | None:
        """如果已布置一次性故障，返回故障原因并立即撤除该故障。"""
        if self.faults.drop_next_command:
            self.faults = self.faults.cleared()
            return "OUTCOME_UNKNOWN"
        if self.faults.reject_next_command:
            self.faults = self.faults.cleared()
            return "REJECTED_BY_DEVICE"
        return None

    def submit(self, command: MissionCommand) -> CommandResult:
        validation_error = self._validate(command)
        if validation_error:
            self._log(f"rejected:{validation_error}")
            return CommandResult.reject(validation_error)

        command_id = command.command_id or self._new_command_id()
        if command_id in self._known_command_ids:
            # 幂等重放：返回已有结果，不重复执行命令。
            self._log(f"replay_ignored:{command_id}")
            return CommandResult.ok(command_id)

        fault = self._consume_fault()
        if fault:
            # 命令未到达设备，状态保持不变；也不能把它记为已知命令，
            # 因此对账结果必须是 NOT_APPLIED。
            self._log(f"fault:{fault}:{command_id}")
            return CommandResult.reject(fault)

        pre_check = self._pre_check(command.kind)
        if pre_check:
            self._log(f"rejected:{pre_check}:{command_id}")
            return CommandResult.reject(pre_check)

        distance = self._distance_for(command)
        battery_error = self._battery_check(distance)
        if battery_error:
            self._log(f"rejected:{battery_error}:{command_id}")
            return CommandResult.reject(battery_error)

        target = self._target_for(command)
        if command.kind == "fly_to" and target is not None:
            nfz_error = self._nfz_check(target)
            if nfz_error:
                self._log(f"rejected:{nfz_error}:{command_id}")
                return CommandResult.reject(nfz_error)

        self._known_command_ids.add(command_id)
        self._apply(command, command_id)
        receipt = Receipt(
            receipt_id=self._new_receipt_id(command_id),
            command_id=command_id,
            result=0,
            tick=self._tick,
        )
        if self.faults.delay_receipt_ticks > 0:
            self._pending.append(
                _Pending(receipt=receipt, remaining_ticks=self.faults.delay_receipt_ticks)
            )
            self._log(f"applied:{command.kind}:{command_id}:receipt_delayed")
        else:
            self._apply_receipt(receipt)
            self._log(f"applied:{command.kind}:{command_id}")
        if self.faults.duplicate_receipt:
            self._apply_receipt(receipt)
        return CommandResult.ok(command_id)

    # ------------------------------------------------------------- 辅助方法
    def _distance_for(self, command: MissionCommand) -> float:
        if command.kind == "takeoff":
            return TAKEOFF_BATTERY_COST_PCT / BATTERY_PCT_PER_METER
        target = self._target_for(command)
        if target is None:
            return 0.0
        px, py, pz = self.state.position
        return float(((target[0] - px) ** 2 + (target[1] - py) ** 2 + (target[2] - pz) ** 2) ** 0.5)

    def _target_for(self, command: MissionCommand) -> tuple[float, float, float] | None:
        if command.kind == "takeoff":
            return (self.state.position[0], self.state.position[1], 20.0)
        if command.kind == "fly_to":
            return (
                float(command.params["x"]),
                float(command.params["y"]),
                float(command.params["z"]),
            )
        if command.kind == "return_home":
            return (0.0, 0.0, 0.0)
        return None

    def _apply(self, command: MissionCommand, command_id: str) -> None:
        if command.kind == "takeoff":
            self.state.status = "AIRBORNE"
            self.state.battery_pct -= TAKEOFF_BATTERY_COST_PCT
            self.state.position = (self.state.position[0], self.state.position[1], 20.0)
        elif command.kind == "fly_to":
            target = self._target_for(command)
            assert target is not None
            self.state.battery_pct -= self._distance_for(command) * BATTERY_PCT_PER_METER
            self.state.distance_m += self._distance_for(command)
            self.state.position = target
        elif command.kind == "capture":
            digest = hashlib.sha256(
                json.dumps(
                    {"cmd": command_id, "pos": list(self.state.position), "tick": self._tick},
                    sort_keys=True,
                ).encode()
            ).hexdigest()
            self.evidence.append(
                EvidenceRecord(
                    evidence_id=self._new_evidence_id(),
                    content_sha256=digest,
                    position=self.state.position,
                    captured_at_tick=self._tick,
                )
            )
        elif command.kind == "return_home":
            self.state.status = "RETURNING"
            self.state.battery_pct -= self._distance_for(command) * BATTERY_PCT_PER_METER
            self.state.distance_m += self._distance_for(command)
            self.state.position = (0.0, 0.0, 0.0)
            self.state.status = "IDLE"

    # ---------------------------------------------------------- 便捷操作
    def takeoff(self, mission_id: str) -> CommandResult:
        return self.submit(MissionCommand("takeoff", {"mission_id": mission_id}))

    def fly_to(self, mission_id: str, x: float, y: float, z: float) -> CommandResult:
        return self.submit(
            MissionCommand("fly_to", {"mission_id": mission_id, "x": x, "y": y, "z": z})
        )

    def capture(self, mission_id: str, camera_id: str) -> CommandResult:
        return self.submit(
            MissionCommand("capture", {"mission_id": mission_id, "camera_id": camera_id})
        )

    def return_home(self, mission_id: str) -> CommandResult:
        return self.submit(MissionCommand("return_home", {"mission_id": mission_id}))

    def reconcile(self, command_id: str) -> str:
        """报告结果未知的命令实际上是否已经执行。"""
        if command_id in self._known_command_ids:
            return "APPLIED"
        return "NOT_APPLIED"

    def last_evidence_id(self) -> str | None:
        return self.evidence[-1].evidence_id if self.evidence else None
