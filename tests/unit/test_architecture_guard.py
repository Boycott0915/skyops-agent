"""Architecture guard: nothing in this project may talk to real drones.

This test exists so that introducing real-device I/O requires a deliberate,
reviewed change rather than an accidental import.
"""

import ast
from importlib import resources
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

FORBIDDEN_MODULES: frozenset[str] = frozenset(
    {
        "paho",
        "paho_mqtt",
        "dronekit",
        "djitellopy",
        "dji",
        "mavsdk",
        "rclpy",
        "pymavlink",
        "droneci",
        "pyserial",
        "serial",
    }
)
FORBIDDEN_ROOTS: frozenset[str] = frozenset(
    {"paho", "dronekit", "dji", "mavsdk", "rclpy", "serial"}
)
NETWORK_MODULES: frozenset[str] = frozenset({"socket", "asyncio", "httpx", "aiohttp", "requests"})

PACKAGE_ROOT = Path(resources.files("skyops"))  # type: ignore[arg-type]


def _import_names(tree: ast.AST) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split(".")[0])
    return names


def _python_files(subpackage: str) -> list[Path]:
    return sorted((PACKAGE_ROOT / subpackage).rglob("*.py"))


def test_simulation_package_has_no_device_or_network_io() -> None:
    offenders: list[str] = []
    for path in _python_files("simulation"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        imported = _import_names(tree)
        bad = imported & (FORBIDDEN_ROOTS | NETWORK_MODULES)
        if bad:
            offenders.append(f"{path.relative_to(PACKAGE_ROOT)}: {sorted(bad)}")
    assert not offenders, f"simulation must stay I/O free, found: {offenders}"


def test_whole_package_has_no_drone_sdk_imports() -> None:
    offenders: list[str] = []
    for path in PACKAGE_ROOT.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        bad = _import_names(tree) & FORBIDDEN_ROOTS
        if bad:
            offenders.append(f"{path.relative_to(PACKAGE_ROOT)}: {sorted(bad)}")
    assert not offenders, f"real drone SDKs are not allowed: {offenders}"


def test_real_device_write_is_disabled_by_default() -> None:
    from skyops.core.config import Settings

    assert Settings(_env_file=None).real_device_write_enabled is False
