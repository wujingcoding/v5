# 19　把复杂报告拆成可检查的小任务

## 先读不依赖模型的部分

执行 `python -m stages 5.5 --demo`。问题要求对德国、法国、意大利的比亚迪生成报告。它只需要三组已授权的市场品牌组合。打开 [report.py](../backend/analysis/report.py)，分别在以下位置观察数据。

|函数|输入重点|输出与原因|
|---|---|---|
|prepare|plan 和 scope|用授权市场及品牌生成 pending，上限 12 组|
|approval|pending|展示每个组合与最多查询次数，等待批准|
|investigate|pending 第一组|先计数，有网点才查售后占比，将本组统计写入 facts|
|summarize|facts 和 skipped|生成带日期的结果表和口径说明，缺失组合单列|

在第一个断点手动算一遍。三组各做两次查询，最多六次。第二次循环时 `pending` 少了一组，`facts` 多了一行。没有分母时不把比例伪造为 0。实际的图条件边在 [report_next](../backend/agent/graph.py) 中。

## 哪个部分真的用了 create_deep_agent

[deep.narrative](../backend/analysis/deep.py) 是可选的报告复核环节。在 [08](08_langchain.md) 的兼容工具调用模型可用后，设置 `AGENT_MODE=qwen` 和 `DEEP_AGENTS=1`，重启后批准一份报告。主图在已经计算出表格之后，才把必要的汇总值传入这段逻辑。

1. `data_tool(rows, as_of)` 用闭包创建 `approved_data`。子任务只能通过它拿到这次的汇总结果。没有数据库连接参数或任意 SQL 接口。
2. 把 [复核技能](../backend/analysis/skills/channel-review/SKILL.md) 复制进本次任务的内存文件系统，声明 `channel-reviewer` 的职责和工具。
3. `create_deep_agent` 组合模型、工具、子任务和技能。主模型可以读技能、调用 `task` 分派复核，收到结果后继续给出观察。模型是否按提示委派依赖具体模型行为。
4. 补充观察和数据库计算的事实分开展示。结论仍需人工核对。没有真实需求、人口、潜在客户和销量数据，就不能宣称网点少等于高市场机会。

这就是本项目中的 Agent harness。外层控制授权、审批、检查点、时间预算、最大 24 次标准工具调用及最终写入。内层提供读取资料、委派和结果返回。一般的单次计数走标准查询，不承担多轮思考的时间和成本。

## 如何在没有模型密钥时学习

运行 `python -m pytest tests/test_integrations.py::test_deep_agent_reads_skill_and_delegates -q`。这个实验用预设的模型输出依次触发 `read_file`、`task`、`approved_data`。真实 Deep Agents 组装和执行工具，测试检查技能内容与工具结果。中间件也消耗图步数，代码将内层图的递归上限设置为 50。这个参数不能等同于最多 50 次模型请求。

**练习**　观察外层的 `facts` 和内层 `approved_data`，写出两者相同的字段。再列出没有进入内层的原始信息，例如账户邮箱、网点详细地址和数据库连接。
