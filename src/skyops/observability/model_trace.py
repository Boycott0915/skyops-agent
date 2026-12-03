"""Langfuse adapter for model calls; raw prompts are never logged by default."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from skyops.observability.redaction import redact


@dataclass(frozen=True)
class ModelObservation:
    run_id: str
    step: str
    model: str
    prompt_version: str
    schema_version: str
    input_digest: str
    output_digest: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    cost_usd: float
    status: str


class ModelObserver(Protocol):
    def record(self, observation: ModelObservation) -> Any: ...


class InMemoryModelObserver:
    def __init__(self) -> None:
        self.items: list[ModelObservation] = []

    def record(self, observation: ModelObservation) -> None:
        self.items.append(observation)


class LangfuseModelObserver:
    def __init__(self, client: Any) -> None:
        self.client = client

    def record(self, observation: ModelObservation) -> Any:
        generation = self.client.start_generation(
            name=observation.step,
            model=observation.model,
            input={"input_digest": observation.input_digest},
            output={"output_digest": observation.output_digest},
            metadata=redact(
                {
                    "run_id": observation.run_id,
                    "prompt_version": observation.prompt_version,
                    "schema_version": observation.schema_version,
                    "status": observation.status,
                    "latency_ms": observation.latency_ms,
                }
            ),
            version=observation.prompt_version,
            level="ERROR" if observation.status == "error" else "DEFAULT",
            usage_details={"input": observation.input_tokens, "output": observation.output_tokens},
            cost_details={"total": observation.cost_usd},
        )
        return generation.end()
