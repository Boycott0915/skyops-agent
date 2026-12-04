"""加载合成演示 fixture。

fixture 随库一起打包，测试和 MCP Server 可以离线使用，不接触任何真实公司数据。
"""

from __future__ import annotations

import json
from importlib import resources
from typing import Any


class FixtureError(Exception):
    pass


_CACHE: dict[str, Any] | None = None


def load_fixtures() -> dict[str, Any]:
    global _CACHE
    if _CACHE is None:
        raw = (
            resources.files("skyops.demo.data")
            .joinpath("demo_fixtures.json")
            .read_text(encoding="utf-8")
        )
        data = json.loads(raw)
        if data.get("schema_version") != "skyops.demo.v1":
            raise FixtureError("unexpected demo fixture schema")
        _CACHE = data
    return _CACHE


def find_asset(asset_id: str) -> dict[str, Any] | None:
    assets: list[dict[str, Any]] = load_fixtures()["assets"]
    for asset in assets:
        if asset["asset_id"] == asset_id:
            return asset
    return None
