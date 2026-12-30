# 07　工作流为什么能在批准时恢复

## 两个 ID 对照着看

`conversation_id` 代表一个聊天话题，可以包含几十轮问答。`run_id` 代表一次任务。每个新任务使用新的 `thread_id=run_id` 存 LangGraph 检查点，在批准时复用原 ID。一个话题可以保留过去很多任务的记录。

[checkpoint.py](../backend/memory/checkpoint.py) 在应用启动时建立异步保存器。文件模式使用 AsyncSqliteSaver，MySQL 使用 AsyncMySaver 和单独的 checkpoint 账号。连接、Cookie、数据库密码和模型客户端都留在运行环境里，图状态只放可序列化的数据。

## 分两次请求观察

```text
POST /api/chat
  → 创建 run 和提问记录
  → prepare 列出要查的国家与品牌
  → approval 中 interrupt 暂停
  → 写入等待审批状态，返回计划和 run_id

POST /api/runs/{run_id}/resume
  → 验证归属、有效期、授权范围和是否已被批准
  → 使用 Command(resume=True) 和原 thread_id
  → 重新进入 approval，interrupt 得到 True
  → 循环查数、保存报告、释放该话题
```

`interrupt` 恢复时会从当前节点开头重新执行。读取列表或拼接提示可以重复，扣款、发信和重复写数据库不能随意放在它前面。本项目批准前不做业务查询。拒绝会结束这项任务。

## 如何证明真的从数据库恢复

在 [test_resume](../tests/test_app.py) 第一个测试客户端关闭处和第二个客户端重新登录处设断点。运行 `python -m pytest tests/test_app.py::test_resume -q`。观察第二次创建的服务仍能读取已保存的图状态，重复提交批准返回 409。

还可以在网页生成报告，看到审批后停止 Web 服务，保留 MySQL 实例。用相同模式重新启动，恢复这段会话并批准。审批有效期 12 小时。登录过期时请先重新登录。

## 并发边界

[acquire](../backend/memory/history.py) 通过条件更新占用当前会话，防止两个请求同时改写上一轮。等待期间其他话题仍然可用。审批后任务状态从 approval 更新为 running 也有条件，防止重复确认。正常结束释放占用，异常中断后用截止时间处理遗留占用。

检查点解决了明确暂停位置的恢复。执行到一半时主进程崩溃，目前不会自动重投。面向高可用服务还要设计独立工作队列、任务租约、幂等写入和失败重试。
