import pytest

from skyops.demo.fixtures import find_asset, load_fixtures

pytestmark = pytest.mark.unit


def test_fixtures_load_with_expected_shape() -> None:
    data = load_fixtures()
    assert data["schema_version"] == "skyops.demo.v1"
    assert len(data["assets"]) >= 3
    assert len(data["scenarios"]) >= 3
    serials = {a["serial_no"] for a in data["assets"]}
    assert all("DEMO" in s for s in serials), "fixtures must be synthetic"


def test_find_asset_returns_copy_semantics_by_identity() -> None:
    assert find_asset("ast_pump_0001")["serial_no"] == "PUMP-DEMO-001"
    assert find_asset("does-not-exist") is None


def test_fixtures_are_cached_and_stable() -> None:
    assert load_fixtures() is load_fixtures()
