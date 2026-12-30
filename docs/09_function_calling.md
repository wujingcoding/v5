# 09　为什么工具参数可以不写进提示词

问「意大利有多少家网点」时，应用希望得到一个可以校验的计划。首先打开 [Decision](../backend/agent/planner.py)。它的 Python 类型定义了可提交的字段、允许的动作和数值范围。`convert_to_openai_tool` 把这个定义转成模型服务能理解的工具描述。

## 拆开看一次请求

下面只保留例子用到的字段。实际请求还会包含更多业务参数。

```json
{
  "messages": [{"role":"user","content":"意大利有多少家网点"}],
  "tools": [{
    "type":"function",
    "function":{
      "name":"submit_query_plan",
      "parameters":{
        "type":"object",
        "properties":{
          "intent":{"type":"string"},
          "action":{"type":"string"},
          "country_code":{"type":"string"}
        }
      }
    }
  }],
  "tool_choice":{"type":"function","function":{"name":"submit_query_plan"}}
}
```

- `messages` 告诉模型业务目标、当前问题和允许的上下文。
- `tools` 用独立的协议字段提供工具名和参数结构。模型服务会处理这个字段，因此不必在提示词重复整份 JSON Schema。
- `tool_choice` 要求支持该协议的服务选择指定工具。名字只控制工具选择，参数形状由 schema 描述。它无法保证内容正确。

LangChain 将返回值解析为 `AIMessage.tool_calls`。合理的一条记录如下。

```json
{"name":"submit_query_plan","args":{"intent":"new","action":"count","country_code":"IT"}}
```

[Client.ask](../backend/llm/client.py) 校验调用数量和名字，再用 `Decision.model_validate` 校验参数。直到 [Nodes.standard](../backend/agent/graph.py) 进入仓库，才真的执行 SQL。`submit_query_plan` 是提交计划的协议名字，不要求项目里存在一个同名查库函数。

## 如何区分格式正确与业务正确

- `limit=500` 超出 Pydantic 允许范围，规划环节可以拒绝。
- `country_code="FR"` 格式合规，但在刚才的问题里选错了国家，需要用标注集评测。
- `country_code="IT"` 即使业务正确，若当前账号只能看德国，也必须由权限层拒绝。
- 查询营业收入时，即便模型猜出了一个合法的网点动作，也不该拿网点数当营收。需要领域边界、拒答样本和业务回归测试。

练习时在 [集成测试](../tests/test_integrations.py) 比较 tool 与 json 两个用例。前者从结构化工具调用取参数，后者从消息正文取 JSON，两者最终都要经过 Pydantic。
