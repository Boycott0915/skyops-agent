"""最小 MCP v1 Server：先学官方 decorator，再进入项目的加固实现。

这里只保留三个基本原语：Tool 执行函数、Resource 提供只读数据、
Prompt 返回可复用模板。它不连接数据库，也不调用真实模型。
"""

from mcp.server.fastmcp import FastMCP

mcp = FastMCP(
    "SkyOps Tutorial",
    host="127.0.0.1",
    port=8010,
    # 仍使用 Streamable HTTP；无状态 JSON 让示例关闭时更干净。
    json_response=True,
    stateless_http=True,
)


@mcp.tool()
def add(a: int, b: int) -> int:
    """把两个整数相加；docstring 会成为客户端看到的工具说明。"""
    return a + b


@mcp.resource("skyops://guide/{topic}")
def read_guide(topic: str) -> str:
    """以 Resource 形式暴露只读资料；{topic} 会由 URI 自动传入。"""
    guides = {"tools": "Tools execute functions.", "resources": "Resources expose data."}
    return guides.get(topic, "Try tools or resources.")


@mcp.prompt()
def review_tool(tool_name: str) -> str:
    """返回 Prompt 文本模板，只证明 prompts/get，不代表调用模型生成答案。"""
    return f"Review {tool_name}: check its input schema, errors, authorization and tests."


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
