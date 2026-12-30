# 00　第一次读一个完整的 Agent 应用

你已经在 V1 到 V4 看过「用户提问 → 结构化条件 → 查询 → 答案」。这里先保留这条主线，每次只多理解一个问题。比如学习持久化时，先别进入向量相似度和 SQL 校验。

## 三种阅读入口

1. 想知道用户看到什么，打开 [项目首页](../README.md) 启动网页。
2. 想知道代码为什么这么走，在 [stages](../stages) 里选当前文件，从 `run` 开始。`python -m stages 5.2 --demo` 使用 FastAPI 的 TestClient 把 HTTP 请求直接交给应用，不用真的监听 8115。调试时按 F11 进入 [lab.ask](../stages/lab.py)，再在后端入口下断点。
3. 想证明重启、越权和失败场景，读 [test_app.py](../tests/test_app.py)。例如 `test_resume` 第一个 with 结束时已经关闭应用和检查点连接，第二个 with 创建全新应用，在同一个临时目录中恢复任务。

八个实验复用最终实现。每个阶段的入口只演示该阶段的功能，不需要在八份重复的业务代码里追踪一个改动。

## 29 章阅读顺序

|阶段|从左到右依次阅读|完成后用自己的话回答|
|---|---|---|
|5.0|00 本文 · [01 安装](01_setup.md) · [02 架构](02_architecture.md) · [03 浏览器](03_frontend.md) · [04 MySQL](04_mysql.md) · [05 登录](05_identity.md)|端口、实例、库和账号分别解决什么问题？|
|5.1|[06 会话记忆](06_memory.md) · [07 检查点](07_checkpoint.md)|恢复会话和恢复任务各用哪个 ID？|
|5.2|[08 LangChain 与网关](08_langchain.md) · [09 工具调用](09_function_calling.md) · [10 LangGraph](10_graph.md)|模型输出 action 后，谁真正选择和调用 Python 函数？|
|5.3|[11 问数与问知识](11_知识库与混合问答.md) · [12 索引与权限](12_文档索引与权限.md) · [13 向量与重排](13_混合检索与向量模型.md)|如果检索出三段资料，为什么不能拿三当网点数？|
|5.4|[14 指标](14_metrics.md) · [15 字段关联](15_schema_linking.md) · [16 Text-to-SQL](16_text_to_sql.md) · [17 SQL 边界](17_sql_guardrails.md) · [18 修正](18_sql_repair.md)|固定参数查询和模型生成 SQL 各用在哪类问题？|
|5.5|[19 Deep Agents](19_deep_agents.md) · [20 MCP 和技能](20_mcp.md)|批准前后各执行了几次查询？谁拿到了只读数据？|
|5.6|[21 SSE](21_streaming.md) · [22 Redis](22_redis.md) · [23 图表与报告](23_charts_reports.md)|如果用户中途刷新，如何区分回答已完成和正在生成？|
|5.7|[24 可观测](24_tracing.md) · [25 离线评测](25_离线评测.md) · [26 容器化](26_docker.md) · [27 调试](27_debugging.md) · [28 面试](28_interview.md)|如果客户说答案不对，如何查到当时的输入、执行范围和结果？|

## 第一条完整练习

在同一个对话里问「德国比亚迪有多少家网点」，刷新页面，再问「那意大利呢」。请在 [聊天接口](../backend/api/chat.py) 的 `chat`、[记忆](../backend/memory/history.py) 的 `start`、[节点](../backend/agent/graph.py) 的 `validate` 和 [仓库](../backend/warehouse/store.py) 的 `run` 各停一次。

- 第一站只看到本次问题和会话 ID。观察 `user.id` 由哪一个依赖提供。
- 第二站读 `conv.previous`。在第二轮时应已有 DE 和 BYD。
- 第三站在 `merge` 后观察 `plan`。国家改成 IT，品牌仍是 BYD。
- 第四站观察 `query` 与 `scope`。前者决定想查什么，后者限制允许查什么。

然后另开会话只问「那意大利呢」。如果出现澄清，说明系统没有把上个话题的筛选条件误带过来。最后问「我上次问了什么」，观察它怎样单独检索你已经完成的提问。
