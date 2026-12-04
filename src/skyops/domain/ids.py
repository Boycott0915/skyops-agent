import secrets
import time

_PREFIXES = {
    "task": "task",
    "run": "run",
    "mission": "mis",
    "evidence": "ev",
    "approval": "apr",
    "grant": "grt",
    "workorder": "wo",
    "event": "evt",
}


def _id(kind: str) -> str:
    # 时间有序前缀让 ID 基本可排序，随机后缀避免并发碰撞。
    ts = int(time.time() * 1000)
    return f"{_PREFIXES[kind]}_{ts:x}{secrets.token_hex(6)}"


def new_task_id() -> str:
    return _id("task")


def new_run_id() -> str:
    return _id("run")


def new_mission_id() -> str:
    return _id("mission")


def new_evidence_id() -> str:
    return _id("evidence")


def new_approval_id() -> str:
    return _id("approval")


def new_grant_id() -> str:
    return _id("grant")


def new_workorder_id() -> str:
    return _id("workorder")


def new_event_id() -> str:
    return _id("event")
