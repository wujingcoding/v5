# 20　工具、MCP 与技能的不同职责

你已经知道工具可以是一个 Python 函数。现在考虑另一个问题。如果提供计算能力的程序独立运行，Agent 怎样知道如何传参和获取结果？

|概念|本项目的实现|解决的问题|
|---|---|---|
|进程内工具|[approved_data](../backend/analysis/deep.py)|同一个 Python 进程直接提供经过批准的结果|
|MCP 服务|[mcp_server.py](../backend/analysis/mcp_server.py)|通过标准协议调用另一个程序提供的计算能力|
|Skill|[SKILL.md](../backend/analysis/skills/channel-review/SKILL.md)|用指令说明如何解读渠道指标、需要哪些边界提示|
|子 Agent|[channel-reviewer](../backend/analysis/deep.py)|单独的模型上下文与工具集合，聚焦复核|

## 看一次真实进程通信

运行 `python -m pytest tests/test_integrations.py::test_mcp_stdio -q`。此时无需联网。客户端以当前解释器启动 `python -m backend.analysis.mcp_server`，通过标准输入输出交换协议消息。

1. `stdio_client` 负责子进程与传输，`ClientSession.initialize()` 完成会话初始化。
2. `session.call_tool("summarize_network", {"counts":[3,4]})` 调用已知名称的工具。
3. 服务用 FastMCP 注册函数并根据参数类型检查输入。例子返回合计 7、最大值 4。
4. 客户端检查是否出错，再读取返回内容。退出上下文时关闭会话。本例没有长期后台端口。

可以只在 V5 的 `.env` 中开启 `ENABLE_MCP=1`，保持 `AGENT_MODE=demo`。批准报告后，`summarize` 把每组计数列表发给子进程，通过结果读取合计。只有本机计算任务使用这个通道，个人文档、账号和业务查询接口不会作为工具参数发出。

## 为什么选一个简单计算来演示协议

用 `sum` 就能完成这个例子，开启 MCP 增加了进程启动成本。教学目的是让你能逐行看到客户端和服务端各做什么。将来要复用独立的指标服务或跨语言能力时，再考虑长连接、认证、权限、超时、日志和版本兼容性。

**边界**　技能文本可以引导模型，但不负责强制授权。授权应发生在工具服务端。实际部署要隔离子进程的环境和操作系统权限。此处子进程是受信的项目内代码，没有为任意第三方工具实现沙箱。
