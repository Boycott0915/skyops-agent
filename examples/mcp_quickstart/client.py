"""Real MCP v1 Client for the decorator-based quickstart Server."""

import asyncio
from typing import Any

from mcp import ClientSession, types
from mcp.client.streamable_http import streamable_http_client
from pydantic import AnyUrl


async def run(url: str = "http://127.0.0.1:8010/mcp") -> dict[str, Any]:
    async with streamable_http_client(url) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            resources = await session.list_resource_templates()
            prompts = await session.list_prompts()
            result = await session.call_tool("add", {"a": 2, "b": 3})
            resource = await session.read_resource(AnyUrl("skyops://guide/tools"))
            prompt = await session.get_prompt("review_tool", {"tool_name": "add"})
            resource_content = resource.contents[0]
            assert isinstance(resource_content, types.TextResourceContents)
            return {
                "tools": [tool.name for tool in tools.tools],
                "resource_templates": [
                    str(item.uriTemplate) for item in resources.resourceTemplates
                ],
                "prompts": [item.name for item in prompts.prompts],
                "tool_result": result.structuredContent,
                "resource_text": resource_content.text,
                "prompt_messages": len(prompt.messages),
            }


async def main() -> None:
    print(await run())


if __name__ == "__main__":
    asyncio.run(main())
