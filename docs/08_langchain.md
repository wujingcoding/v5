# 08　LangChain 在 Qwen 通信中做什么

早期版本用 HTTPX 手动组装 `messages`、`tools` 和 `tool_choice`。V5 在 [Client](../backend/llm/client.py) 使用 `langchain_openai.ChatOpenAI` 组装兼容 Chat Completions 的请求。服务商由 base_url、模型名和认证决定。类名并不能说明实际运行的模型。

## 从离线切换到在线

1. 在 V5 根目录执行 `if (-not (Test-Path .env)) { Copy-Item .env.example .env }`。不要复制旧项目的整个配置。
2. 打开 V5 自己的 `.env`。按你的网关合同填写下列字段，模型名示例沿用你提供的名称。

```dotenv
V5_DB=mysql
AGENT_MODE=qwen
QWEN_API_URL=填写网关提供的兼容接口根地址
QWEN_DEFAULT_MODEL=aiyy-dashscope/qwen-plus
QWEN_API_KEY=填写自己的密钥
QWEN_PLAN_FORMAT=tool
```

3. `base_url` 填网关规定的前缀。若完整地址是 `https://example.invalid/v1/chat/completions`，前缀应为 `https://example.invalid/v1`。若网关直接在根路径提供该接口，前缀就是根地址。不要凭猜测添加第二个 `/v1`。带真实凭据时使用经过批准的加密连接。原有企业网关的权限和协议需要在你的网络里验证。
4. 重启服务。先用一条合成问题验证标准查询，再试动态聚合。网关不支持工具调用但能返回规范 JSON 时可以改 `QWEN_PLAN_FORMAT=json`。Deep Agents 仍依赖工具支持。
5. 需要语义向量时另配 [嵌入模型](13_混合检索与向量模型.md)。聊天接口和 embeddings 接口职责不同，不能假设同一密钥有两种权限。

## 调试时看哪些值

在 [graph.Nodes.plan](../backend/agent/graph.py) 看 `question`、`previous`、`summary` 和偏好。进入 `Runtime.ask` 再进入 `Client.ask` 看工具结构、`result.tool_calls` 和 `result.usage_metadata`。不要在截图里显示客户端配置或认证头。

离线模式没有创建 ChatOpenAI 对象。在线时，标准问数通常只需要一次规划。动态分析还要生成 SQL，混合问题还可能调用归纳。每个外层执行阶段在下一次调用前检查 7 次请求和累计 24000 token 的预算，单次限制 1400 个输出 token。用量是网关返回的统计，缺失时无法精确计费。可选 Deep Agents 调用另有图步数和总超时限制，未合并到这组 token 统计。

## 没有网关也能看协议

打开 [集成测试](../tests/test_integrations.py)，找 `MockTransport`。运行 `python -m pytest tests/test_integrations.py -q`。它让真实的客户端构建请求，再由本地代码返回预设模型响应。你能检查请求体以及工具调用解析，不能据此推断真实模型的规划准确率。
