"""Minimal MCP v1 Server using the official decorator-based tutorial style."""

from mcp.server.fastmcp import FastMCP

mcp = FastMCP(
    "SkyOps Tutorial",
    host="127.0.0.1",
    port=8010,
    json_response=True,
    stateless_http=True,
)


@mcp.tool()
def add(a: int, b: int) -> int:
    """Add two integers; the docstring becomes the tool description."""
    return a + b


@mcp.resource("skyops://guide/{topic}")
def read_guide(topic: str) -> str:
    """Expose read-only learning material as an MCP Resource."""
    guides = {"tools": "Tools execute functions.", "resources": "Resources expose data."}
    return guides.get(topic, "Try tools or resources.")


@mcp.prompt()
def review_tool(tool_name: str) -> str:
    """Return a reusable prompt template; this does not call a model."""
    return f"Review {tool_name}: check its input schema, errors, authorization and tests."


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
