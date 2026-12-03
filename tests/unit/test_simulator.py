"""Acceptance tests for the deterministic simulator (written before implementation)."""

import json

import pytest

from skyops.simulation.faults import FaultProfile
from skyops.simulation.simulator import Simulator
from skyops.simulation.types import MissionCommand, SimulationSnapshot

pytestmark = pytest.mark.unit


def _seeded() -> Simulator:
    sim = Simulator()
    sim.reset()
    return sim


def _fly_and_capture(sim: Simulator) -> str:
    sim.takeoff("m-1")
    sim.fly_to("m-1", 10.0, 5.0, 20.0)
    sim.capture("m-1", "cam-1")
    return sim.last_evidence_id() or ""


def test_initial_state_is_idle_and_matches_snapshot() -> None:
    sim = _seeded()
    snap = sim.snapshot()
    assert snap == SimulationSnapshot.initial()
    assert sim.state.status == "IDLE"
    assert sim.state.position == (0.0, 0.0, 0.0)
    assert sim.state.battery_pct == 100.0


def test_same_actions_produce_identical_state() -> None:
    a, b = _seeded(), _seeded()
    for sim in (a, b):
        sim.takeoff("m-1")
        sim.fly_to("m-1", 10.0, 5.0, 20.0)
        sim.capture("m-1", "cam-1")
        sim.return_home("m-1")
    assert a.snapshot() == b.snapshot()
    assert a.events == b.events


def test_snapshot_json_is_stable_across_runs() -> None:
    a, b = _seeded(), _seeded()
    for sim in (a, b):
        sim.takeoff("m-1")
    assert json.dumps(a.snapshot().to_dict(), sort_keys=True) == json.dumps(
        b.snapshot().to_dict(), sort_keys=True
    )


def test_restore_resumes_from_saved_snapshot() -> None:
    sim = _seeded()
    sim.takeoff("m-1")
    sim.fly_to("m-1", 10.0, 5.0, 20.0)
    saved = sim.snapshot()
    sim.return_home("m-1")
    assert sim.state.status == "IDLE"

    restored = Simulator()
    restored.restore(saved)
    assert restored.snapshot() == saved
    assert restored.state.status == "AIRBORNE"
    restored.return_home("m-1")
    assert restored.state.position == (0.0, 0.0, 0.0)


def test_rejected_command_when_not_airborne() -> None:
    sim = _seeded()
    result = sim.fly_to("m-1", 10.0, 5.0, 20.0)
    assert result.accepted is False
    assert result.reason == "NOT_AIRBORNE"
    assert sim.state.status == "IDLE"


def test_rejected_command_when_battery_is_insufficient() -> None:
    sim = _seeded()
    sim.takeoff("m-1")
    sim.set_battery(15.0)
    result = sim.fly_to("m-1", 500.0, 500.0, 20.0)
    assert result.accepted is False
    assert result.reason == "LOW_BATTERY"
    assert sim.state.battery_pct == 15.0


def test_fly_to_moves_and_consumes_battery_deterministically() -> None:
    sim = _seeded()
    sim.takeoff("m-1")
    battery_after_takeoff = sim.state.battery_pct
    assert battery_after_takeoff == pytest.approx(98.0)
    sim.fly_to("m-1", 0.0, 100.0, 20.0)  # due north: clear of both no-fly zones
    assert sim.state.position == (0.0, 100.0, 20.0)
    assert sim.state.battery_pct == pytest.approx(98.0 - 100.0 / 250.0)
    assert sim.state.distance_m == pytest.approx(100.0)


def test_no_fly_zone_rejects_direct_path() -> None:
    sim = _seeded()
    sim.takeoff("m-1")
    result = sim.fly_to("m-1", 200.0, 0.0, 20.0)  # crosses NFZ-1
    assert result.accepted is False
    assert result.reason == "NO_FLY_ZONE"
    assert sim.state.position == (0.0, 0.0, 20.0) or sim.state.position == (0.0, 0.0, 0.0)


def test_capture_records_evidence_reference() -> None:
    sim = _seeded()
    evidence_id = _fly_and_capture(sim)
    assert evidence_id.startswith("ev-")
    record = sim.evidence[-1]
    assert record.evidence_id == evidence_id
    assert len(record.content_sha256) == 64
    assert record.position == (10.0, 5.0, 20.0)


def test_fault_drop_makes_outcome_unknown_then_reconcile() -> None:
    sim = _seeded()
    sim.takeoff("m-1")
    sim.set_faults(FaultProfile(drop_next_command=True))
    result = sim.fly_to("m-1", 10.0, 0.0, 20.0)
    assert result.accepted is False
    assert result.reason == "OUTCOME_UNKNOWN"
    # Nothing changed, and the caller must reconcile instead of blindly retrying.
    assert sim.state.position == (0.0, 0.0, 20.0)
    assert sim.reconcile("m-1") == "NOT_APPLIED"


def test_fault_delayed_receipt_delivers_later() -> None:
    sim = _seeded()
    sim.takeoff("m-1")
    sim.set_faults(FaultProfile(delay_receipt_ticks=2))
    cmd = MissionCommand("fly_to", params={"x": 10.0, "y": 0.0, "z": 20.0})
    ack = sim.submit(cmd)
    assert ack.accepted is True
    # The state already changed, but the receipt is delayed: callers must not
    # treat the absence of a receipt as failure and must not blindly retry.
    assert sim.state.position == (10.0, 0.0, 20.0)
    assert len(sim.pending_receipts()) == 1
    assert sim.applied_receipts() == 1  # only the takeoff receipt so far
    sim.tick()
    assert sim.applied_receipts() == 1
    sim.tick()
    assert sim.pending_receipts() == []
    assert sim.applied_receipts() == 2


def test_fault_duplicate_receipt_is_idempotent() -> None:
    sim = _seeded()
    sim.takeoff("m-1")
    sim.set_faults(FaultProfile(duplicate_receipt=True))
    cmd = MissionCommand("fly_to", params={"x": 10.0, "y": 0.0, "z": 20.0})
    sim.submit(cmd)
    # Both copies were delivered, but only one was applied; the duplicate was ignored.
    assert sim.applied_receipts() == 2  # takeoff + one fly_to receipt
    assert sum(1 for e in sim.events if "duplicate_receipt_ignored" in e) == 1


def test_invalid_command_is_rejected_without_state_change() -> None:
    sim = _seeded()
    before = sim.snapshot()
    result = sim.submit(MissionCommand("rm_rf", params={}))
    assert result.accepted is False
    assert result.reason == "UNKNOWN_COMMAND"
    after = sim.snapshot()
    # Drone state is untouched; only an audit event records the rejection.
    assert after.drone == before.drone
    assert after.tick == before.tick
    assert after.events == (*before.events, "0:rejected:UNKNOWN_COMMAND")


def test_command_ids_are_deterministic_per_run() -> None:
    a, b = _seeded(), _seeded()
    assert a.next_command_id() == b.next_command_id()
