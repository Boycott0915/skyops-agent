from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal


@dataclass(frozen=True)
class FaultProfile:
    """Controllable failure injection for the simulator.

    All flags default to ``False`` so the simulator behaves normally unless a
    test explicitly asks for a fault.
    """

    drop_next_command: bool = False
    delay_receipt_ticks: int = 0
    duplicate_receipt: bool = False
    reject_next_command: bool = False
    low_battery_threshold_pct: float = 20.0

    def cleared(self) -> FaultProfile:
        return replace(
            self,
            drop_next_command=False,
            delay_receipt_ticks=0,
            duplicate_receipt=False,
            reject_next_command=False,
        )


FaultReason = Literal[
    "NOT_AIRBORNE",
    "ALREADY_AIRBORNE",
    "LOW_BATTERY",
    "NO_FLY_ZONE",
    "OUTCOME_UNKNOWN",
    "UNKNOWN_COMMAND",
    "REJECTED_BY_DEVICE",
    "INVALID_PARAMS",
]
