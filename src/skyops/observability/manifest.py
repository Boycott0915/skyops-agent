"""Immutable Run Manifest and replay boundary."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from skyops.db.models import RunManifestRecord
from skyops.observability.redaction import redact


@dataclass(frozen=True)
class RunManifest:
    run_id: str
    code_version: str
    graph_version: str
    model: str
    prompt_version: str
    tool_versions: dict[str, str]
    policy_version: str
    data_snapshot: str
    config: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    @classmethod
    def create(cls, **kwargs: Any) -> RunManifest:
        kwargs["config"] = redact(kwargs.get("config", {}))
        return cls(**kwargs)

    def canonical_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))

    @property
    def content_hash(self) -> str:
        return "sha256:" + hashlib.sha256(self.canonical_json().encode()).hexdigest()

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "code_version": self.code_version,
            "graph_version": self.graph_version,
            "model": self.model,
            "prompt_version": self.prompt_version,
            "tool_versions": dict(sorted(self.tool_versions.items())),
            "policy_version": self.policy_version,
            "data_snapshot": self.data_snapshot,
            "config": self.config,
            "created_at": self.created_at,
        }

    def replay(self) -> dict[str, Any]:
        """Replay is read-only by definition; it never re-executes a side effect."""
        return {
            "mode": "replay",
            "run_id": self.run_id,
            "manifest_hash": self.content_hash,
            "side_effects_enabled": False,
        }


class ManifestConflict(Exception):
    pass


class ManifestRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def save(self, manifest: RunManifest) -> bool:
        existing = await self.session.get(RunManifestRecord, manifest.run_id)
        if existing is not None:
            if existing.manifest_hash != manifest.content_hash:
                raise ManifestConflict("run manifest is immutable and content differs")
            return False
        self.session.add(
            RunManifestRecord(
                run_id=manifest.run_id,
                manifest_json=manifest.to_dict(),
                manifest_hash=manifest.content_hash,
            )
        )
        await self.session.commit()
        return True

    async def get(self, run_id: str) -> RunManifestRecord | None:
        return await self.session.get(RunManifestRecord, run_id)
