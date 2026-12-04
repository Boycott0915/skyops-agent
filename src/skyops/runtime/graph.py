"""LangGraph 教学图：持久化状态、人工中断和跨实例恢复。

核心不是无人机业务，而是三个语义：
1. 每个节点只返回需要合并进 GraphState 的局部结果；
2. Checkpointer 在节点边界保存状态，新的图实例可凭 thread_id 继续；
3. interrupt() 在审批点暂停，Command(resume=...) 从该节点开头重入。

恢复时节点可能被重入，所以副作用必须幂等。这里用 side_effects 列表
帮助测试核对 execute 是否重复执行；它不是业务数据库的替代品。
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Any, Literal, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import interrupt

from skyops.domain.grants import GrantIssuer
from skyops.domain.ids import new_approval_id, new_evidence_id, new_grant_id
from skyops.domain.state_machine import TaskState
from skyops.simulation.faults import FaultProfile
from skyops.simulation.simulator import Simulator


class ApprovalDecision(StrEnum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"


Phase = Literal[
    "EVIDENCE",
    "DIAGNOSING",
    "PLANNING",
    "VALIDATING",
    "WAITING_APPROVAL",
    "EXECUTING",
    "VERIFYING",
    "SUCCEEDED",
    "MANUAL_REVIEW",
]


class GraphInput(TypedDict):
    task_id: str
    asset_id: str
    fault: str | None


def _append(left: list[str] | None, right: list[str] | None) -> list[str]:
    # Reducer：节点只返回“本次新增项”，LangGraph 将它追加到已有列表，
    # 避免恢复时把历史 side_effects 整份覆盖。
    return [*(left or []), *(right or [])]


class GraphState(TypedDict, total=False):
    task_id: str
    asset_id: str
    fault: str | None
    phase: Phase
    evidence_ids: Annotated[list[str], _append]
    # 用 Reducer 追加，而不是由某个节点覆盖全部副作用历史。
    side_effects: Annotated[list[str], _append]
    approval_id: str | None
    grant_id: str | None
    drone_final_status: str | None
    verified: bool
    reasons: Annotated[list[str], _append]


def _simulator_for(state: GraphState) -> Simulator:
    # 每次按输入重建纯内存仿真器；没有任何真实设备 I/O。
    # Checkpointer 保存 GraphState，不保存真实无人机状态。
    sim = Simulator()
    sim.reset()
    if state.get("fault"):
        sim.set_faults(FaultProfile(**{str(state["fault"]): True}))
    return sim


# ------------------------------------------------------------------- nodes
async def collect_evidence(state: GraphState) -> dict[str, Any]:
    from skyops.demo.fixtures import find_asset

    asset = find_asset(state["asset_id"])
    assert asset is not None, f"unknown asset {state['asset_id']}"
    sim = _simulator_for(state)
    sim.takeoff(state["task_id"])
    fly = sim.fly_to(
        state["task_id"],
        float(asset["position"]["x"]),
        float(asset["position"]["y"]),
        20.0,
    )
    if not fly.accepted:
        return {
            "phase": "MANUAL_REVIEW",
            "reasons": [fly.reason or "route_rejected"],
            "verified": False,
        }
    sim.capture(state["task_id"], "cam-main")
    return {
        "phase": "DIAGNOSING",
        "evidence_ids": [new_evidence_id() for _ in sim.evidence],
        "side_effects": ["collect_evidence"],
    }


async def diagnose(state: GraphState) -> dict[str, Any]:
    return {"phase": "PLANNING", "side_effects": ["diagnose"]}


async def plan(state: GraphState) -> dict[str, Any]:
    return {"phase": "VALIDATING", "side_effects": ["plan"]}


async def validate(state: GraphState) -> dict[str, Any]:
    return {"phase": "WAITING_APPROVAL", "side_effects": ["validate"]}


async def approval_gate(state: GraphState) -> dict[str, Any]:
    """先暂停等待人工决定，再按结果继续；这是教学图自己的审批入口。"""
    # interrupt 会抛出 LangGraph 专用控制信号并保存 checkpoint。
    # 恢复时 interrupt() 的返回值就是 Command(resume=...) 中的内容。
    decision: ApprovalDecision = interrupt(
        {"phase": "WAITING_APPROVAL", "task_id": state["task_id"]}
    )
    if decision != "APPROVE":
        return {"phase": "MANUAL_REVIEW", "reasons": ["approval_rejected"], "verified": False}

    approval_id = new_approval_id()
    intent = {"task_id": state["task_id"], "asset_id": state["asset_id"], "route_version": "1"}
    # 注意：这个 issuer 只存在于当前 Python 进程，用于演示图恢复，
    # 与 HTTP ApprovalService 的 PostgreSQL Grant 不是同一份状态。
    issuer = GrantIssuer()
    issuer.record_approval(approval_id, status="APPROVED", intent_digest=GrantIssuer.digest(intent))
    grant = issuer.issue(new_grant_id(), approval_id=approval_id, mission_id=state["task_id"])
    issuer.claim(
        grant.grant_id,
        current_intent_digest=GrantIssuer.digest(intent),
        mission_id=state["task_id"],
    )
    return {
        "phase": "EXECUTING",
        "approval_id": approval_id,
        "grant_id": grant.grant_id,
        "side_effects": ["grant_claimed"],
    }


async def execute(state: GraphState) -> dict[str, Any]:
    sim = Simulator()
    sim.reset()
    sim.takeoff(state["task_id"])
    home = sim.return_home(state["task_id"])
    return {
        "phase": "VERIFYING",
        "drone_final_status": sim.state.status,
        "reasons": [] if home.accepted else [home.reason or "return_home_rejected"],
        "side_effects": ["execute"],
    }


async def verify(state: GraphState) -> dict[str, Any]:
    # 最终状态由确定性代码核验，不能因为节点名叫 execute 就认定成功。
    reasons = list(state.get("reasons", []))
    if state.get("drone_final_status") != "IDLE":
        reasons.append("drone_not_idle")
    if not state.get("evidence_ids"):
        reasons.append("no_evidence")
    if reasons:
        return {"phase": "MANUAL_REVIEW", "reasons": reasons, "verified": False}
    return {"phase": "SUCCEEDED", "verified": True, "side_effects": ["verify"]}


# ------------------------------------------------------------------- edges
def _after_collect(state: GraphState) -> str:
    return "manual" if state["phase"] == "MANUAL_REVIEW" else "diagnose"


def _after_approval(state: GraphState) -> str:
    return "manual" if state["phase"] == "MANUAL_REVIEW" else "execute"


def build_graph(checkpointer: BaseCheckpointSaver[Any]) -> CompiledStateGraph[Any, Any, Any, Any]:
    g = StateGraph(GraphState)
    g.add_node("collect_evidence", collect_evidence)
    g.add_node("diagnose", diagnose)
    g.add_node("plan", plan)
    g.add_node("validate", validate)
    g.add_node("approval_gate", approval_gate)
    g.add_node("execute", execute)
    g.add_node("verify", verify)

    g.add_edge(START, "collect_evidence")
    g.add_conditional_edges(
        "collect_evidence", _after_collect, {"manual": END, "diagnose": "diagnose"}
    )
    g.add_edge("diagnose", "plan")
    g.add_edge("plan", "validate")
    g.add_edge("validate", "approval_gate")
    g.add_conditional_edges("approval_gate", _after_approval, {"manual": END, "execute": "execute"})
    g.add_edge("execute", "verify")
    g.add_edge("verify", END)
    # 编译时注入持久化 Checkpointer；调用时还必须提供相同的 thread_id，
    # 新图实例才能找到原来的审批中断点。
    return g.compile(checkpointer=checkpointer)


PHASE_TO_TASK_STATE: dict[Phase, TaskState] = {
    "EVIDENCE": TaskState.EVIDENCE_COLLECTING,
    "DIAGNOSING": TaskState.DIAGNOSING,
    "PLANNING": TaskState.PLANNING,
    "VALIDATING": TaskState.VALIDATING,
    "WAITING_APPROVAL": TaskState.WAITING_APPROVAL,
    "EXECUTING": TaskState.EXECUTING,
    "VERIFYING": TaskState.VERIFYING,
    "SUCCEEDED": TaskState.SUCCEEDED,
    "MANUAL_REVIEW": TaskState.MANUAL_REVIEW,
}
