# 24　如何定位一条客户反馈

问题「刚才那条回答为什么不对」有三种常见原因。可能选错了指标，可能数据没有覆盖，可能查询本身正确但解释错了。要先把这三个位置区分开。

## 先用本地审计

1. 用 owner 发一个查询，打开开发者工具，查看 `POST /api/chat` 中 start 事件的 `run_id`。
2. 在同一登录浏览器打开 `/api/runs/实际的运行ID`。可见任务状态和指标。owner 还可看到自己这轮记录的查询结构、状态和返回行数。其他用户不能读取你的记录。
3. 找到 [Runtime.audit](../backend/agent/runtime.py) 的写入点。它保存 SQL 结构与统计信息，不额外存储整张结果表。问答的最终表格在消息记录中。反馈独立保存，不会自动被当作正确的训练案例。
4. 对照快照日期、问题和授权范围。若 SQL 生成尝试了多次，优先检查 [生成与修正](18_sql_repair.md) 和字段口径。

|字段|如何解释|
|---|---|
|elapsed_ms|当前执行阶段耗时，包含申请模型和读取数据，不包含等待用户审批的时间|
|calls、tokens|外层模型适配器请求次数和网关已返回的用量，离线为 0|
|tools|逻辑数据工具访问次数，可包含缓存命中|
|cache_hits|未实际访问仓库的缓存命中次数|
|sources|知识检索返回的片段数，只有相关执行路径才出现|
|sql_attempts|动态 SQL 生成次数，能区分初次成功和修正后成功|

## 追踪一次请求

[tracing.provider](../backend/observability/tracing.py) 建立 OpenTelemetry TracerProvider。一次执行对应 `agent.run` span。模型调用、`query.count`、`query.analysis` 或 `rag.search` 作为子区间记录。span 可以理解为某段操作的起止时刻和附加数值。通过 trace ID 可以定位耗时发生在哪一段。暂停后恢复会开始新的执行阶段，用同一个 run ID 关联。

默认没有外部导出。可运行 `python -m pytest tests/test_operations.py::test_tracing -q`，通过进程内收集器观察父子关系。使用自管的 OTLP HTTP 接收器或支持 OTLP 的 Langfuse 服务时，把授权的完整 traces 接收地址填入 `OTEL_ENDPOINT`，将服务要求的完整 Authorization 头值填入 `OTEL_AUTH`。私有凭据只留在独立配置里，重启后用合成问题验证。该适配器只导出基础追踪数据，不自动创建远端评测集或上传完整提示词。

## 从反馈做回归

例如「用户问意大利，系统沿用了柏林」就应编写一个两轮样本，断言修改国家时移除城市，同时保留品牌。先在测试中复现，修正合并逻辑后再跑 [200 条离线评测](25_离线评测.md)。线上监控还应区分模型协议错误、超时、未覆盖、正常澄清和用户主动取消。统计指标不能直接替代答案正确率。
