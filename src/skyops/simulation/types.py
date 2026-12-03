from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


@dataclass(frozen=True)
class GeoPoint:
    x: float
    y: float
    z: float

    def as_tuple(self) -> tuple[float, float, float]:
        return (self.x, self.y, self.z)


@dataclass(frozen=True)
class NoFlyZone:
    zone_id: str
    min_x: float
    min_y: float
    max_x: float
    max_y: float

    def contains(self, x: float, y: float) -> bool:
        return self.min_x <= x <= self.max_x and self.min_y <= y <= self.max_y


@dataclass(frozen=True)
class EvidenceRecord:
    evidence_id: str
    content_sha256: str
    position: tuple[float, float, float]
    captured_at_tick: int


@dataclass(frozen=True)
class Receipt:
    receipt_id: str
    command_id: str
    result: int
    tick: int


@dataclass(frozen=True)
class MissionCommand:
    kind: Literal["takeoff", "fly_to", "capture", "return_home"]
    params: dict[str, float | str] = field(default_factory=dict)
    command_id: str = ""


@dataclass(frozen=True)
class CommandResult:
    accepted: bool
    reason: str | None
    command_id: str = ""

    @classmethod
    def ok(cls, command_id: str) -> CommandResult:
        return cls(accepted=True, reason=None, command_id=command_id)

    @classmethod
    def reject(cls, reason: str) -> CommandResult:
        return cls(accepted=False, reason=reason)


@dataclass
class DroneState:
    status: Literal["IDLE", "AIRBORNE", "RETURNING"] = "IDLE"
    position: tuple[float, float, float] = (0.0, 0.0, 0.0)
    battery_pct: float = 100.0
    distance_m: float = 0.0

    def copy(self) -> DroneState:
        return DroneState(
            status=self.status,
            position=self.position,
            battery_pct=self.battery_pct,
            distance_m=self.distance_m,
        )


@dataclass(frozen=True)
class SimulationSnapshot:
    tick: int
    drone: DroneState
    evidence: tuple[EvidenceRecord, ...]
    events: tuple[str, ...]
    applied_receipt_ids: tuple[str, ...]

    @classmethod
    def initial(cls) -> SimulationSnapshot:
        return cls(
            tick=0,
            drone=DroneState(),
            evidence=(),
            events=(),
            applied_receipt_ids=(),
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "tick": self.tick,
            "drone": {
                "status": self.drone.status,
                "position": list(self.drone.position),
                "battery_pct": self.drone.battery_pct,
                "distance_m": self.drone.distance_m,
            },
            "evidence": [
                {
                    "evidence_id": e.evidence_id,
                    "content_sha256": e.content_sha256,
                    "position": list(e.position),
                    "captured_at_tick": e.captured_at_tick,
                }
                for e in self.evidence
            ],
            "events": list(self.events),
            "applied_receipt_ids": list(self.applied_receipt_ids),
        }
