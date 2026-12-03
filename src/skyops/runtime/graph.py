"""LangGraph runtime: explicit state graph with persistence and HITL.

Why a graph instead of the synchronous service loop from Step 4?
----------------------------------------------------------------
* Each node is an idempotent step with a declared input/output contract.
* The checkpointer persists after every superstep, so a worker can die between
  nodes and resume without re-running completed work.
* ``interrupt()`` in ``approval_gate`` suspends execution and waits for a human;
  resuming with ``Command(resume=...)`` re-enters only that node.

Side-effect rule: nodes that mutate the simulator append to ``side_effects`` in
state. On resume LangGraph re-executes the interrupted node, so any node must
be written so that re-running it with the same input is harmless; the tests
assert that ``execute`` runs exactly once across a pause/resume cycle.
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
    return [*(left or []), *(right or [])]


class GraphState(TypedDict, total=False):
    task_id: str
    asset_id: str
    fault: str | None
    phase: Phase
    evidence_ids: Annotated[list[str], _append]
    side_effects: Annotated[list[str], _append]
    approval_id: str | None
    grant_id: str | None
    drone_final_status: str | None
    verified: bool
    reasons: Annotated[list[str], _append]


def _simulator_for(state: GraphState) -> Simulator:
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
    """Interrupt for a human decision, then mint and consume a single-use grant."""
    decision: ApprovalDecision = interrupt(
        {"phase": "WAITING_APPROVAL", "task_id": state["task_id"]}
    )
    if decision != "APPROVE":
        return {"phase": "MANUAL_REVIEW", "reasons": ["approval_rejected"], "verified": False}

    approval_id = new_approval_id()
    intent = {"task_id": state["task_id"], "asset_id": state["asset_id"], "route_version": "1"}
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
