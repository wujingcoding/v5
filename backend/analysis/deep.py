"""报告的两种扩展。仅经授权的汇总值可发给内存 Deep Agent 或本机 MCP 子进程。"""

import json
import sys
from pathlib import Path


async def compute(counts):
    """通过本机 MCP 客户端协商工具，提交匿名计数。"""
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(command=sys.executable, args=["-m", "backend.analysis.mcp_server"])
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        result = await session.call_tool("summarize_network", {"counts": counts})
        if result.isError:
            raise ValueError("指标工具执行失败")
        return json.loads(result.content[0].text)


def data_tool(rows, as_of):
    """用闭包限制可见的报告快照与结果。"""
    from langchain_core.tools import tool

    @tool
    def approved_data() -> str:
        """读取本次已审批的市场、品牌、数量及售后占比。"""
        return json.dumps(dict(snapshot=as_of, rows=rows), ensure_ascii=False)

    return approved_data


async def narrative(model, rows, as_of):
    """仅在显式启用时让 Deep Agents 编排复核。采用内存文件系统，不提供数据库凭据。"""
    from deepagents import create_deep_agent
    from deepagents.backends.utils import create_file_data

    approved_data = data_tool(rows, as_of)
    skill = Path(__file__).with_name("skills") / "channel-review" / "SKILL.md"
    analyst = {
        "name": "channel-reviewer",
        "description": "分析各品牌网点及售后覆盖差异",
        "system_prompt": "调用 approved_data。基于已核验的合成数据写出差异，禁止编造数字。",
        "tools": [approved_data],
        "model": model,
    }
    agent = create_deep_agent(
        model=model,
        tools=[approved_data],
        subagents=[analyst],
        skills=["/skills/"],
        system_prompt="按 channel-review 技能调用 channel-reviewer 复核。仅用中文输出两句观察。",
    )
    files = {"/skills/channel-review/SKILL.md": create_file_data(skill.read_text(encoding="utf8"))}
    state = await agent.ainvoke(
        {"messages": [("user", "复核已批准的渠道分析结果")], "files": files}, config={"recursion_limit": 50}
    )
    return str(state["messages"][-1].content)[:1400]
