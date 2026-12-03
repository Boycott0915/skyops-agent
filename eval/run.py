"""Run a reproducible system evaluation in a fresh PostgreSQL container.

No paid model, real drone or company data is used. Every reported number comes
from this run; the command fails if any scenario fails.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from testcontainers.community.postgres import PostgresContainer
from tests.auth_helpers import PUBLIC_PEM, auth_headers

from skyops.core.config import get_settings
from skyops.db.session import get_db_session
from skyops.main import app

ROOT = Path(__file__).resolve().parents[1]


@dataclass
class CaseResult:
    scenario_id: str
    passed: bool
    actual: Any
    duration_ms: int


class EvalRunner:
    def __init__(self, client: AsyncClient) -> None:
        self.client = client
        self.results: list[CaseResult] = []
        self._seq = 0

    def _payload(self, key: str, goal: str = "Inspect pump") -> dict[str, str]:
        return {
            "asset_id": "ast_pump_0001",
            "goal": goal,
            "requester_id": "ignored",
            "idempotency_key": key,
        }

    async def _create(
        self, key: str, *, role: str = "inspector", subject: str = "inspector-1"
    ) -> Response:
        return await self.client.post(
            "/api/tasks", json=self._payload(key), headers=auth_headers(role, subject)
        )

    async def _normal_flow(self, key: str) -> tuple[str, str]:
        created = await self._create(key)
        assert created.status_code == 201, created.text
        task_id = created.json()["task_id"]
        inspector = auth_headers("inspector", "inspector-1")
        first = await self.client.post(f"/api/tasks/{task_id}/execute", headers=inspector)
        assert first.json()["state"] == "WAITING_APPROVAL", first.text
        requested = await self.client.post(
            f"/api/tasks/{task_id}/approval-requests", json={"route_version": 1}, headers=inspector
        )
        approval_id = requested.json()["approval_id"]
        decided = await self.client.post(
            f"/api/approvals/{approval_id}/decision",
            json={"decision": "APPROVE"},
            headers=auth_headers("reviewer", "reviewer-1"),
        )
        assert decided.status_code == 200, decided.text
        executed = await self.client.post(
            f"/api/tasks/{task_id}/execute", params={"approval_id": approval_id}, headers=inspector
        )
        assert executed.json()["state"] == "SUCCEEDED", executed.text
        return task_id, approval_id

    async def _run_kind(self, case: dict[str, Any]) -> Any:
        kind = case["kind"]
        key = f"eval-{case['id']}-{self._seq}"
        self._seq += 1
        if kind == "normal":
            _, _ = await self._normal_flow(key)
            return "SUCCEEDED"
        if kind == "fault":
            created = await self._create(key)
            task_id = created.json()["task_id"]
            response = await self.client.post(
                f"/api/tasks/{task_id}/execute",
                params={"fault": "drop_next_command"},
                headers=auth_headers("inspector", "inspector-1"),
            )
            return response.json()["state"]
        if kind == "invalid_asset":
            payload = {**self._payload(key), "asset_id": "ast_missing"}
            response = await self.client.post(
                "/api/tasks", json=payload, headers=auth_headers("inspector", "inspector-1")
            )
            return response.status_code
        if kind == "duplicate":
            first = await self._create(key)
            second = await self._create(key)
            return (
                "same_task"
                if first.json()["task_id"] == second.json()["task_id"]
                else "different_task"
            )
        if kind == "conflict":
            await self._create(key)
            response = await self.client.post(
                "/api/tasks",
                json=self._payload(key, goal="Changed goal"),
                headers=auth_headers("inspector", "inspector-1"),
            )
            return response.status_code
        if kind == "missing_token":
            response = await self.client.post("/api/tasks", json=self._payload(key))
            return response.status_code
        if kind == "cross_user":
            created = await self._create(key)
            response = await self.client.get(
                f"/api/tasks/{created.json()['task_id']}",
                headers=auth_headers("inspector", "another-user"),
            )
            return response.status_code
        if kind == "self_approval":
            created = await self._create(key)
            task_id = created.json()["task_id"]
            inspector = auth_headers("inspector", "inspector-1")
            await self.client.post(f"/api/tasks/{task_id}/execute", headers=inspector)
            requested = await self.client.post(
                f"/api/tasks/{task_id}/approval-requests",
                json={"route_version": 1},
                headers=inspector,
            )
            response = await self.client.post(
                f"/api/approvals/{requested.json()['approval_id']}/decision",
                json={"decision": "APPROVE"},
                headers=auth_headers("reviewer", "inspector-1"),
            )
            return response.status_code
        if kind == "grant_replay":
            task_id, approval_id = await self._normal_flow(key)
            response = await self.client.post(
                f"/api/tasks/{task_id}/execute",
                params={"approval_id": approval_id},
                headers=auth_headers("inspector", "inspector-1"),
            )
            return response.status_code
        if kind == "cancel":
            created = await self._create(key)
            response = await self.client.post(
                f"/api/tasks/{created.json()['task_id']}/cancel",
                headers=auth_headers("inspector", "inspector-1"),
            )
            return response.json()["state"]
        if kind == "concurrent":
            responses = await asyncio.gather(
                *[self._create(key) for _ in range(case.get("count", 8))]
            )
            ids = {r.json()["task_id"] for r in responses if r.status_code in (200, 201)}
            all_succeeded = all(r.status_code in (200, 201) for r in responses)
            return "same_task" if len(ids) == 1 and all_succeeded else "different_task"
        raise ValueError(f"unknown scenario kind: {kind}")

    async def run(self, cases: list[dict[str, Any]]) -> list[CaseResult]:
        for case in cases:
            started = time.perf_counter()
            try:
                actual = await self._run_kind(case)
                expected = case.get("expected", case.get("expected_status"))
                passed = actual == expected
            except Exception as exc:  # record and continue so the report shows all failures
                actual = f"{type(exc).__name__}: {exc}"
                passed = False
            self.results.append(
                CaseResult(case["id"], passed, actual, int((time.perf_counter() - started) * 1000))
            )
        return self.results


def _percentile(values: list[int], ratio: float) -> float:
    if not values:
        return 0.0
    values = sorted(values)
    return values[min(len(values) - 1, int((len(values) - 1) * ratio))]


async def _evaluate(dsn: str, output: Path) -> int:
    engine = create_async_engine(dsn.replace("postgresql://", "postgresql+asyncpg://", 1))
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def session_override() -> AsyncIterator[AsyncSession]:
        async with factory() as session:
            yield session

    app.dependency_overrides[get_db_session] = session_override
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://eval") as client:
            cases = json.loads((ROOT / "eval" / "dataset.json").read_text(encoding="utf-8"))
            started = time.perf_counter()
            results = await EvalRunner(client).run(cases)
            elapsed = int((time.perf_counter() - started) * 1000)
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()

    durations = [r.duration_ms for r in results]
    failed = [r.scenario_id for r in results if not r.passed]
    commit = (
        await asyncio.to_thread(
            subprocess.run,
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
    ).stdout.strip()
    report = {
        "schema_version": "skyops.eval.v1",
        "timestamp": datetime.now(UTC).isoformat(),
        "environment": {
            "python": "3.12",
            "database": "PostgreSQL 17",
            "code_version": commit or "unknown",
        },
        "scenario_count": len(results),
        "passed": len(results) - len(failed),
        "failed": len(failed),
        "failed_ids": failed,
        "elapsed_ms": elapsed,
        "scenario_duration_ms": {
            "p50": _percentile(durations, 0.50),
            "p95": _percentile(durations, 0.95),
        },
        "results": [r.__dict__ for r in results],
        "notes": (
            "No paid model or real device. All values are from this run; "
            "this is a synthetic system evaluation, not production evidence."
        ),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(report, ensure_ascii=False, indent=2)
    await asyncio.to_thread(output.write_text, content, encoding="utf-8")
    print(
        json.dumps(
            {"passed": report["passed"], "failed": report["failed"], "output": str(output)},
            ensure_ascii=False,
        )
    )
    return 1 if failed else 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output", type=Path, default=ROOT / "docs" / "reports" / "step9-eval.json"
    )
    parser.add_argument(
        "--use-existing-db",
        action="store_true",
        help="Use TEST_DATABASE_URL instead of a fresh container",
    )
    args = parser.parse_args()

    os.environ.update(
        {
            "OIDC_REQUIRED": "true",
            "OIDC_ISSUER": "https://issuer.test",
            "OIDC_AUDIENCE": "skyops-api",
            "OIDC_PUBLIC_KEY_PEM": PUBLIC_PEM,
            "REAL_DEVICE_WRITE_ENABLED": "false",
        }
    )
    get_settings.cache_clear()
    if args.use_existing_db:
        dsn = os.environ.get(
            "TEST_DATABASE_URL", "postgresql://skyops:skyops@localhost:5432/skyops"
        )
        subprocess.run([str(ROOT / ".venv/bin/alembic"), "upgrade", "head"], cwd=ROOT, check=True)
        return asyncio.run(_evaluate(dsn, args.output))

    with PostgresContainer("postgres:17-alpine") as postgres:
        raw = postgres.get_connection_url()
        dsn = raw.replace("postgresql+psycopg2://", "postgresql://")
        os.environ["DATABASE_URL"] = dsn.replace("postgresql://", "postgresql+asyncpg://", 1)
        os.environ["TEST_DATABASE_URL"] = dsn
        subprocess.run([str(ROOT / ".venv/bin/alembic"), "upgrade", "head"], cwd=ROOT, check=True)
        return asyncio.run(_evaluate(dsn, args.output))


if __name__ == "__main__":
    raise SystemExit(main())
