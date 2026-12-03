import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit


def test_evaluation_dataset_has_unique_ids_and_valid_expectations() -> None:
    path = Path(__file__).parents[2] / "eval" / "dataset.json"
    cases = json.loads(path.read_text(encoding="utf-8"))
    ids = [case["id"] for case in cases]
    assert len(ids) == len(set(ids))
    assert len(cases) >= 10
    for case in cases:
        assert case["kind"]
        assert "expected" in case or "expected_status" in case
