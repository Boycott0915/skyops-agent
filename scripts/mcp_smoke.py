"""Run a real MCP initialize/list/call smoke test against a configured server."""

import argparse
import asyncio
import json
from typing import Any

from skyops.mcp.client import ConfiguredMCPClient
from skyops.mcp.config import load_mcp_config


async def main(url: str | None) -> None:
    client = ConfiguredMCPClient(load_mcp_config(), url=url)
    tools = await client.list_tools()
    result = await client.call_tool("asset.get", {"asset_id": "ast_pump_0001"})
    payload: dict[str, Any] = {
        "tools": sorted(tool.name for tool in tools.tools),
        "is_error": result.isError,
        "structured_content": result.structuredContent,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", help="Override the configured MCP endpoint")
    args = parser.parse_args()
    asyncio.run(main(args.url))
