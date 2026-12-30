"""由 pytest 验证在线协议和报告扩展。只模拟模型输出，实际使用 ChatOpenAI、Deep Agents 与本机 MCP。"""
import asyncio
import json
from functools import partial

import httpx
import pytest
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_openai import ChatOpenAI
from pydantic import Field

from backend.agent.planner import PROMPT, Decision
from backend.analysis.deep import compute, narrative
from backend.core.config import Settings
from backend.llm import client
from backend.text_to_sql.generator import generate

QUESTION = "德国网点超过30家的城市"
STATEMENT = "SELECT city, COUNT(*) AS total FROM scoped_outlets GROUP BY city HAVING COUNT(*) > 30"
PLAN = {"intent": "new", "action": "analysis", "country_code": "DE"}
SKILL = "/skills/channel-review/SKILL.md"


@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    """不继承追踪开关和 API 密钥，仅允许使用测试提供的模拟信息。"""
    for key in ("LANGCHAIN_TRACING", "LANGCHAIN_TRACING_V2", "LANGSMITH_TRACING"):
        monkeypatch.setenv(key, "false")
    for key in ("OPENAI_API_KEY", "OPENAI_PROXY", "LANGCHAIN_API_KEY", "LANGSMITH_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")


def model_reply(name, values, use_tool):
    """构造兼容接口的响应，模拟函数调用或普通 JSON 文本两种格式。"""
    text = json.dumps(values)
    message = {"role": "assistant", "content": text}
    if use_tool:
        function = {"name": name, "arguments": text}
        message["tool_calls"] = [{"id": "mock-call", "type": "function", "function": function}]
        message["content"] = None
    choice = {"index": 0, "finish_reason": "tool_calls" if use_tool else "stop", "message": message}
    return httpx.Response(200, json={
        "id": "mock-answer", "object": "chat.completion", "model": "mock-model", "created": 1,
        "choices": [choice], "usage": {"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10}
    })


def inspect_request(request, use_tool):
    """校对 URL、数据边界、工具名及参数结构，按请求类型生成本地回复。"""
    assert str(request.url) == "https://mock.invalid/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer mock-no-key"
    payload = json.loads(request.content)
    system, user = payload["messages"]
    assert system["role"] == "system" and user["role"] == "user"
    data = json.loads(user["content"])
    assert data["question"] == QUESTION
    planning = "previous" in data
    name, field = ("submit_query_plan", "action") if planning else ("submit_sql", "sql")
    if use_tool:
        assert payload["tool_choice"] == {"type": "function", "function": {"name": name}}
        tool, = payload["tools"]
        assert tool["function"]["name"] == name
        assert field in tool["function"]["parameters"]["properties"]
    else:
        assert "tools" not in payload and "tool_choice" not in payload
        assert "仅输出 JSON" in system["content"] and f'"{field}"' in system["content"]
    return model_reply(name, PLAN if planning else {"sql": STATEMENT}, use_tool)


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["tool", "json"])
async def test_chat_openai_planning_and_sql(monkeypatch, mode):
    """真实序列化计划与 SQL 两次请求，解析 Pydantic 返回并累计调用和 token。"""
    transport = httpx.MockTransport(partial(inspect_request, use_tool=mode == "tool"))
    settings = Settings(mode="qwen", gateway="https://mock.invalid/v1", key="mock-no-key",
                        model="mock-model", model_format=mode)
    metrics = {"calls": 0, "tokens": 0}
    async with httpx.AsyncClient(transport=transport, trust_env=False) as wire:
        monkeypatch.setattr(client, "ChatOpenAI", partial(ChatOpenAI, http_async_client=wire))
        model = client.Client(settings)
        ask = partial(model.ask, metrics=metrics)
        plan = await ask(PROMPT, {"question": QUESTION, "previous": {}}, Decision, "submit_query_plan")
        assert plan.model_dump(exclude_unset=True) == PLAN
        assert await generate(ask, QUESTION, 1, "按城市统计网点数量", {}) == STATEMENT
        assert metrics == {"calls": 2, "tokens": 20}
        with pytest.raises(ValueError, match="预算不足"):
            await model.ask(PROMPT, {}, Decision, "submit_query_plan", {"calls": 7, "tokens": 0})


class ScriptedModel(FakeMessagesListChatModel):
    """给真实 Deep Agent 提供脚本化工具调用，保存每轮输入供断言。"""

    history: list = Field(default_factory=list)

    def bind_tools(self, tools, **kwargs):
        """记录编排器实际传入的可用工具，模拟模型侧的绑定过程。"""
        return self.bind(bound_names=[tool.name for tool in tools])

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        """检查每个预设请求都能从实际工具列表找到，并保存工具返回。"""
        self.history.append(messages)
        for call in self.responses[self.i].tool_calls:
            assert call["name"] in kwargs["bound_names"]
        return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)


def request_tool(name, **args):
    """模拟模型生成的单次工具调用消息。"""
    return AIMessage(content="", tool_calls=[{"id": f"call_{name}", "name": name, "args": args}])


@pytest.mark.asyncio
async def test_deep_agent_reads_skill_and_delegates():
    """真实编译图并读取内存技能，子智能体必须能调用获批数据工具。"""
    observation = "意大利 BYD 合成网点为 3 家。"
    final = observation + "请按 2026-03-31 的快照口径解读。"
    model = ScriptedModel(responses=[
        request_tool("read_file", file_path=SKILL),
        request_tool("task", subagent_type="channel-reviewer", description="读取获批表格并核对数量"),
        request_tool("approved_data"),
        AIMessage(content=observation),
        AIMessage(content=final),
    ])
    rows = [["IT", "BYD", 3, 50.0]]
    text = await narrative(model, rows, "2026-03-31")
    assert text == final and len(model.history) == 5
    assert SKILL in str(model.history[0][0].content)
    replies = {m.name: m.content for turn in model.history for m in turn if isinstance(m, ToolMessage)}
    assert "没有分母时不要计算增长率" in replies["read_file"]
    assert json.loads(replies["approved_data"]) == {"snapshot": "2026-03-31", "rows": rows}
    assert observation in replies["task"]


def test_mcp_stdio():
    """启动真实本地 MCP 子进程，验证协商、工具调用和结果反序列化。"""
    result = asyncio.run(asyncio.wait_for(compute([3, 4]), timeout=60))
    assert result == {"total": 7, "max": 4}
