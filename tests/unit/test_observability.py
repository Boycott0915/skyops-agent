import pytest

from skyops.observability.manifest import RunManifest
from skyops.observability.model_trace import (
    InMemoryModelObserver,
    LangfuseModelObserver,
    ModelObservation,
)
from skyops.observability.redaction import redact

pytestmark = pytest.mark.unit


def _manifest(**overrides) -> RunManifest:  # type: ignore[no-untyped-def]
    values = {
        "run_id": "run-1",
        "code_version": "abc123",
        "graph_version": "graph-v1",
        "model": "qwen-test",
        "prompt_version": "prompt-v1",
        "tool_versions": {"asset.get": "1.0.0"},
        "policy_version": "policy-v1",
        "data_snapshot": "snapshot-v1",
        "config": {"password": "must-not-leak", "region": "demo"},
        "created_at": "2026-12-03T00:00:00+00:00",
    }
    values.update(overrides)
    return RunManifest.create(**values)


def test_manifest_is_deterministic_and_redacts_secrets() -> None:
    manifest = _manifest()
    assert manifest.content_hash == _manifest().content_hash
    assert "must-not-leak" not in manifest.canonical_json()
    assert manifest.config["password"] == "[REDACTED]"


def test_replay_is_explicitly_read_only() -> None:
    result = _manifest().replay()
    assert result["mode"] == "replay"
    assert result["side_effects_enabled"] is False


def test_redaction_handles_nested_values() -> None:
    value = redact({"outer": {"authorization": "x", "items": [{"api_key": "y", "safe": 1}]}})
    assert value["outer"]["authorization"] == "[REDACTED]"
    assert value["outer"]["items"][0]["api_key"] == "[REDACTED]"
    assert value["outer"]["items"][0]["safe"] == 1


def test_in_memory_model_observer_records_observation() -> None:
    observer = InMemoryModelObserver()
    observer.record(_observation())
    assert len(observer.items) == 1


def test_langfuse_adapter_records_model_usage_without_raw_prompt() -> None:
    captured = {}

    class Generation:
        def end(self):  # type: ignore[no-untyped-def]
            return "ended"

    class FakeLangfuse:
        def start_generation(self, **kwargs):  # type: ignore[no-untyped-def]
            captured.update(kwargs)
            return Generation()

    result = LangfuseModelObserver(FakeLangfuse()).record(_observation())
    assert result == "ended"
    assert captured["model"] == "qwen-test"
    assert captured["usage_details"] == {"input": 10, "output": 20}
    assert captured["input"] == {"input_digest": "sha256:in"}
    assert "prompt text" not in str(captured)


def _observation() -> ModelObservation:
    return ModelObservation(
        run_id="run-1",
        step="diagnose",
        model="qwen-test",
        prompt_version="v1",
        schema_version="schema-v1",
        input_digest="sha256:in",
        output_digest="sha256:out",
        input_tokens=10,
        output_tokens=20,
        latency_ms=50,
        cost_usd=0.01,
        status="ok",
    )
