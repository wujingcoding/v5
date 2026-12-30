"""仅公开无数据库权限的确定性指标计算。由 V5 报告任务通过 stdio 调用。"""

from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import Field

server = FastMCP("Atlas 指标计算")


@server.tool()
def summarize_network(counts: Annotated[list[int], Field(min_length=1, max_length=12)]) -> dict:
    """从每个市场品牌的已去重计数计算合计与最大值。"""
    return {"total": sum(counts), "max": max(counts)}


if __name__ == "__main__":
    server.run(transport="stdio")
