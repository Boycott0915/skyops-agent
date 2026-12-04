"""LangGraph 运行时验收测试（Step 5）。

重点验证：
* 使用真实 PostgreSQL Checkpointer 持久化图状态；
* 使用 interrupt 在 WAITING_APPROVAL 暂停；
* 使用 Command(resume=...) 从检查点继续；
* 已产生副作用的节点在恢复时不会重复执行；
* 审批拒绝会进入 MANUAL_REVIEW，不再执行仿真动作。
"""

import pytest
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.types import Command

from skyops.runtime.graph import ApprovalDecision, build_graph
from skyops.runtime.state import GraphInput, GraphState

pytestmark = pytest.mark.integration


@pytest.fixture
async def saver(pg_dsn: str):
    async with AsyncPostgresSaver.from_conn_string(pg_dsn) as s:
        await s.setup()
        yield s


@pytest.fixture
def pg_dsn() -> str:
    import os

    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not configured")
    return url


async def _drain(stream) -> tuple[GraphState, list[str]]:
    """消费异步事件流，返回最终状态和节点执行顺序。"""
    state: GraphState | None = None
    nodes: list[str] = []
    async for mode, chunk in stream:
        if mode == "values":
            state = chunk
        elif mode == "updates" and isinstance(chunk, dict):
            nodes.extend(chunk.keys())
    assert state is not None
    return state, nodes


@pytest.mark.asyncio
async def test_graph_pauses_at_approval_and_persists_checkpoint(saver) -> None:
    graph = build_graph(saver)
    cfg = {"configurable": {"thread_id": "t-pause"}}
    state, nodes = await _drain(
        graph.astream(
            GraphInput(task_id="task-pause", asset_id="ast_pump_0001"),
            cfg,
            stream_mode=["values", "updates"],
        )
    )
    assert state["phase"] == "WAITING_APPROVAL"
    # approval_gate 内触发 interrupt 时，LangGraph 会发出 __interrupt__ 更新。
    assert "approval_gate" in nodes or "__interrupt__" in nodes
    assert state["evidence_ids"], "evidence must be collected before approval"

    snap = await graph.aget_state(cfg)
    assert snap.next == ("approval_gate",), "graph should be interrupted before approval_gate"
    assert snap.values["phase"] == "WAITING_APPROVAL"


@pytest.mark.asyncio
async def test_resume_with_approve_executes_once(saver) -> None:
    graph = build_graph(saver)
    cfg = {"configurable": {"thread_id": "t-approve"}}
    await _drain(
        graph.astream(
            GraphInput(task_id="task-approve", asset_id="ast_pump_0001"),
            cfg,
            stream_mode=["values", "updates"],
        )
    )

    state, nodes = await _drain(
        graph.astream(
            Command(resume=ApprovalDecision.APPROVE), cfg, stream_mode=["values", "updates"]
        )
    )
    assert state["phase"] == "SUCCEEDED"
    assert state["verified"] is True
    assert nodes.count("execute") == 1, "execute must run exactly once"
    assert "collect_evidence" not in nodes, "resume must not re-run completed nodes"


@pytest.mark.asyncio
async def test_resume_with_reject_goes_to_manual_review_without_execution(saver) -> None:
    graph = build_graph(saver)
    cfg = {"configurable": {"thread_id": "t-reject"}}
    await _drain(
        graph.astream(
            GraphInput(task_id="task-reject", asset_id="ast_pump_0001"),
            cfg,
            stream_mode=["values", "updates"],
        )
    )
    state, nodes = await _drain(
        graph.astream(
            Command(resume=ApprovalDecision.REJECT), cfg, stream_mode=["values", "updates"]
        )
    )
    assert state["phase"] == "MANUAL_REVIEW"
    assert "execute" not in nodes


@pytest.mark.asyncio
async def test_checkpointer_round_trip_across_graph_instances(saver) -> None:
    """模拟进程恢复：创建全新的图实例，从数据库检查点继续执行。"""
    cfg = {"configurable": {"thread_id": "t-restart"}}
    first = build_graph(saver)
    await _drain(
        first.astream(
            GraphInput(task_id="task-restart", asset_id="ast_pump_0001"),
            cfg,
            stream_mode=["values"],
        )
    )

    second = build_graph(saver)  # 新图实例，但使用相同的 thread_id。
    snap = await second.aget_state(cfg)
    assert snap.values["phase"] == "WAITING_APPROVAL"
    assert snap.next == ("approval_gate",)

    state, nodes = await _drain(
        second.astream(
            Command(resume=ApprovalDecision.APPROVE), cfg, stream_mode=["values", "updates"]
        )
    )
    assert state["phase"] == "SUCCEEDED"
    assert nodes.count("execute") == 1


@pytest.mark.asyncio
async def test_double_resume_is_rejected(saver) -> None:
    graph = build_graph(saver)
    cfg = {"configurable": {"thread_id": "t-double"}}
    await _drain(
        graph.astream(
            GraphInput(task_id="task-double", asset_id="ast_pump_0001"),
            cfg,
            stream_mode=["values"],
        )
    )
    await _drain(
        graph.astream(Command(resume=ApprovalDecision.APPROVE), cfg, stream_mode=["values"])
    )
    # 图已经完成，再次 resume 不得重复执行任何节点。
    state, nodes = await _drain(
        graph.astream(
            Command(resume=ApprovalDecision.APPROVE), cfg, stream_mode=["values", "updates"]
        )
    )
    assert state["phase"] == "SUCCEEDED"
    assert nodes.count("execute") == 0


@pytest.mark.asyncio
async def test_history_records_every_superstep(saver) -> None:
    graph = build_graph(saver)
    cfg = {"configurable": {"thread_id": "t-history"}}
    await _drain(
        graph.astream(
            GraphInput(task_id="task-history", asset_id="ast_pump_0001"),
            cfg,
            stream_mode=["values"],
        )
    )
    await _drain(
        graph.astream(Command(resume=ApprovalDecision.APPROVE), cfg, stream_mode=["values"])
    )
    history = [s async for s in graph.aget_state_history(cfg)]
    assert len(history) >= 3
    # 最早快照只有原始输入、没有 phase；后续快照才包含阶段状态。
    phases = [h.values.get("phase") for h in history]
    assert "SUCCEEDED" in phases and "WAITING_APPROVAL" in phases
