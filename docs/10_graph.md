# 10　谁将 state 传给下一个节点

## 借助一条请求读源码

1. [start](../backend/memory/history.py) 构造 `payload`，包含当前问题、前一轮条件、摘要、权限范围。
2. [invoke](../backend/api/chat.py) 调用 `await build(ctx).ainvoke(payload, config)`。这里的 payload 是 LangGraph 的初始输入，与发送给模型服务的 HTTP 请求体是两个不同对象。
3. [build](../backend/agent/graph.py) 用 `StateGraph(State)` 注册节点和边。`START` 后进入 `plan_request`，LangGraph 把当前状态传给 `Nodes.plan(state)`。
4. 节点返回 `{"decision": ...}`。框架按状态字段合入增量，然后调用 `validate`。没有专门 reducer 的字段以新值覆盖旧值。报告节点若想累积行，需要显式返回旧列表加新行。
5. `route` 只返回下一站名称。遇到澄清、拒答或授权失败，服务端会结束或返回边界说明。成功后工作流将 `reply` 交回 [finish](../backend/memory/history.py) 保存。

## 这几个动作由谁决定

|问题|意图或动作|服务器下一步|
|---|---|---|
|「比亚迪几家」|count，缺市场|保存未完成条件并澄清|
|「意大利」|refine，继承 count|standard_query 读快照|
|「意大利网点超过 30 家的城市」|analysis|sql_analysis 检索字段并校验候选|
|「网点如何去重」|knowledge|只检索知识|
|「意大利有多少家并解释口径」|count 且 explain|先查数据，再检索|
|「生成德法渠道报告」|report|准备、审批、循环、汇总。离线请写完整国家名|

模型给出的是候选意图。图的边、工具集合、权限、最大步骤和退出条件由应用控制。看 `market_review` 的条件边，每次消耗一个 `pending` 组合；没有剩余工作时进入 `report_summary`。这个循环可复现，也方便在每步保存检查点。

## async 和线程在这里如何配合

模型网络调用使用异步客户端，等待时可以执行其他协程。PyMySQL、文档解析和本地向量查询提供同步接口，部分耗时操作通过 `asyncio.to_thread` 放到工作线程。把同步函数外层改成 `async def` 不能让里面的阻塞调用自动交出控制权。短小的应用库事务仍有同步路径，大并发上线前要用压测定位并处理阻塞。

**动手观察**　运行 `python -m stages 5.2 --demo`。澄清、正常查数、拒答的工具次数依次应该为 0、1、0。再读 `test_routes`，看测试怎样检查这些事实。
