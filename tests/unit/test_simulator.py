"""确定性仿真器的验收测试（先于实现编写）。"""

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
    sim.fly_to("m-1", 0.0, 100.0, 20.0)  # 向正北飞行，避开两个禁飞区。
    assert sim.state.position == (0.0, 100.0, 20.0)
    assert sim.state.battery_pct == pytest.approx(98.0 - 100.0 / 250.0)
    assert sim.state.distance_m == pytest.approx(100.0)


def test_no_fly_zone_rejects_direct_path() -> None:
    sim = _seeded()
    sim.takeoff("m-1")
    result = sim.fly_to("m-1", 200.0, 0.0, 20.0)  # 航线会穿过 NFZ-1。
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
    # 状态没有变化；调用方必须先对账，不能盲目重试。
    assert sim.state.position == (0.0, 0.0, 20.0)
    assert sim.reconcile("m-1") == "NOT_APPLIED"


def test_fault_delayed_receipt_delivers_later() -> None:
    sim = _seeded()
    sim.takeoff("m-1")
    sim.set_faults(FaultProfile(delay_receipt_ticks=2))
    cmd = MissionCommand("fly_to", params={"x": 10.0, "y": 0.0, "z": 20.0})
    ack = sim.submit(cmd)
    assert ack.accepted is True
    # 状态已经改变，但回执延迟到达：调用方不能把“暂时没有回执”
    # 当成失败，也不能盲目重发命令。
    assert sim.state.position == (10.0, 0.0, 20.0)
    assert len(sim.pending_receipts()) == 1
    assert sim.applied_receipts() == 1  # 此时只有起飞回执。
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
    # 两份回执都已送达，但只有一份被应用，重复回执被忽略。
    assert sim.applied_receipts() == 2  # 当前已有起飞和一次 fly_to 两条回执。
    assert sum(1 for e in sim.events if "duplicate_receipt_ignored" in e) == 1


def test_invalid_command_is_rejected_without_state_change() -> None:
    sim = _seeded()
    before = sim.snapshot()
    result = sim.submit(MissionCommand("rm_rf", params={}))
    assert result.accepted is False
    assert result.reason == "UNKNOWN_COMMAND"
    after = sim.snapshot()
    # 无人机状态不变，只在审计事件中记录这次拒绝。
    assert after.drone == before.drone
    assert after.tick == before.tick
    assert after.events == (*before.events, "0:rejected:UNKNOWN_COMMAND")


def test_command_ids_are_deterministic_per_run() -> None:
    a, b = _seeded(), _seeded()
    assert a.next_command_id() == b.next_command_id()
