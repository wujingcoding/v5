# 27　用断点追踪一条问题

先只跟踪“德国比亚迪有多少家？统计口径是什么？”。你的目标是看到问题如何变成结构化条件，条件如何变成数据库查询，最后又怎样和资料库的引用合并。观察完成后，再看追问、动态 SQL 和审批。

## 准备两个调试器

1. 用 VS Code 打开 `v5_enterprise_agent` 这一层目录。按总指南完成独立环境与合成数据初始化。先用 `AGENT_MODE=demo`，保证问题可复现。不要把已有业务库作为调试目标。
2. 安装 VS Code 的 Python 和 Python Debugger 扩展。按 Ctrl + Shift + P，选择 Python: Select Interpreter，选 V5 的 `.venv\Scripts\python.exe`。
3. 先停止已占用 8115 的本项目服务，避免重复打开本地索引。
4. 在 VS Code 的“运行和调试”选择自带的“V5 网页与后端（独立 MySQL）”，按 F5。已有 [launch.json](../.vscode/launch.json) 可以直接使用。若需要把调试超时调整为 600 秒，以下为可选的额外调试配置示例。请使用单进程，避免 `--reload` 导致断点命中另一个进程。

```json
{
  "version": "0.2.0",
  "configurations": [
    {
      "name": "调试 Dealer Atlas",
      "type": "debugpy",
      "request": "launch",
      "module": "uvicorn",
      "args": ["backend.main:app", "--host", "127.0.0.1", "--port", "8115"],
      "cwd": "${workspaceFolder}",
      "justMyCode": true,
      "env": {"V5_DB": "mysql", "AGENT_MODE": "demo", "TASK_TIMEOUT": "600"}
    }
  ]
}
```

5. 在第二个终端执行 `Set-Location .\frontend`、`npm.cmd ci`、`npm.cmd run dev`。开发模式会显示原始 TSX，适合逐行观察。打开 Vite 打印的本地地址，注册实验账号或登录。
6. 浏览器按 F12，Network 勾选 Preserve log，Sources 面板按 Ctrl + P 搜索 `Thread.tsx`。点击行号打断点。Python 代码在 VS Code 中打断点。浏览器和 VS Code 的暂停互相独立。

> 初学时每次只启用三四个断点。服务端超时是按时间计算，长时间停在断点也可能导致超时。完成后关闭调试服务，恢复普通启动参数。

## 第一轮　浏览器发送了什么

在输入框**手动输入**“德国比亚迪有多少家？统计口径是什么？”并回车。点示例卡片会直接调用 `submit`，略过第一个断点。

| 次序 | 源文件与断点所在语句 | 观察值 |
| --- | --- | --- |
| 1 | [Thread.tsx](../frontend/src/Thread.tsx) 的 `chat.submit(draft.trim())` | `draft` 是用户原文，`chat.view.id` 在新对话中为空 |
| 2 | [useChat.ts](../frontend/src/useChat.ts) 的 `if(!id)` | 首次创建会话，执行下一行后 `id` 有值，后续追问复用 |
| 3 | 同文件 `await stream(url,body,...)` | `body` 只有 `conversation_id` 和 `message`，没有用户指定的组织 ID、权限或上轮条件 |
| 4 | [api.ts](../frontend/src/api.ts) 的 `await fetch` | 观察 url、method。请求体是 JSON 字符串。不要输出凭据或登录请求体 |

浏览器按 F8 继续。Network 现在有 `chat` 请求。接下来切回 VS Code。

## 第二轮　服务端什么时候得到 State

| 次序 | 位置 | 关注点 |
| --- | --- | --- |
| 1 | [api/chat.py](../backend/api/chat.py) 的 `run,payload=start(...)` | `body.message` 与浏览器一致。FastAPI 已通过依赖注入得到 `user` |
| 2 | [memory/history.py](../backend/memory/history.py) 的 `payload=dict(...)` | 观察 `conv.previous`、`conv.summary` 和 `run.scope`。上轮条件来自这条会话 |
| 3 | [api/chat.py](../backend/api/chat.py) 的 `state=await build(ctx).ainvoke(...)` | `payload` 是初始图输入，`config["configurable"]["thread_id"]` 是本次运行 ID |
| 4 | [agent/graph.py](../backend/agent/graph.py) 的 `Nodes.plan` | `state["question"]` 与原文一致。离线调用 `offline`，在线调用 `ctx.ask` |
| 5 | `Nodes.validate` 的 `plan, memory = resolve_conditions(...)` | 观察 `state["decision"]`。F11 进入 `resolve_conditions`，在 `merge` 后核对 `action=count`、`country_code=DE`、`brands=["BYD"]` |
| 6 | `route` 返回的条件边 | 路由进入 `standard_query`。模型负责提出意图，后端负责根据意图和校验结果选择可执行节点 |

**为什么 `plan` 没有手动调用 `validate`？**　`build` 中的边定义了执行顺序。节点接收当前 State 并返回局部更新，例如 `{"decision": ...}`。LangGraph 合并这些更新，再把结果传给下一节点。变量 `ctx` 另行保存运行时依赖，例如数据库、用户身份、事件队列。这样检查点无需序列化连接对象。

VS Code 用 F5 继续到下一个断点，F10 执行当前行，F11 进入被调用的函数。对 `ainvoke` 建议 F5 跳到业务节点，在框架内部一路 F11 往往会看到大量调度代码。

## 第三轮　数值与引用在哪里汇合

1. 在 [runtime.py](../backend/agent/runtime.py) 的 `Runtime.fixed` 观察 `query` 和 `self.scope`。前者是本次条件，后者是账号的查询上限。若缓存命中，后面的数据库断点可能跳过。改问一个此前未问过的市场，或换新测试账户。
2. 在 [store.py](../backend/warehouse/store.py) 的 `Warehouse.run` 观察 `params`。在 `_read` 的 `result = execute(...)` 看 `full`，你会看到服务端范围过滤与统计 SQL 组合在一起。不要在调试窗口再次调用 execute，也不要手动读取结果游标，否则可能提前消费数据。
3. 在 [graph.py](../backend/agent/graph.py) 的 `Nodes.package` 观察 `data["count"]`、`data["as_of"]` 和 `data["rows"]`。这一步的网点数来自数据库。
4. 在 `after_data` 检查 `state["explain"]`。成功且需要口径时进入 `knowledge`，观察 `hits` 中的 `section`、`source`、`text`，再看如何向原来的 `reply` 追加说明。
5. 在 [memory/history.py](../backend/memory/history.py) 的 `finish` 检查 `result["route"]` 应为 `hybrid`，确认 `conv.previous` 被有效计划更新。跟踪到 `return message(item)` 后继续执行，让事务完成。
6. 浏览器 [api.ts](../frontend/src/api.ts) 给 `receive(event)` 加条件断点 `event.type === "done"`。观察 `event.message.result`，核对步骤、数量、引用和快照日期。按 F8 后页面渲染答案。

## 第四轮　只换一句话观察变化

| 提问或操作 | 断点 | 应该解释清楚的现象 |
| --- | --- | --- |
| 同一对话问“只看柏林呢？” | [planner.py](../backend/agent/planner.py) 的 `merge` | 本轮只补 city，沿用原市场、品牌和计数动作 |
| 刷新后追问“那法国呢？” | `merge` 的 `base.pop("city",None)` | 原德国城市不应带到法国，品牌和动作仍可沿用 |
| 新对话问“意大利网点超过5家且售后占比低于50%的城市，按网点数量降序” | [generator.py](../backend/text_to_sql/generator.py) 的 `generate`，接着 [store.py](../backend/warehouse/store.py) 的 `validate_sql` 和 `cost_check` | 离线走 compose_demo，在线检查模型候选。比较候选、校验后 SQL、服务端拼入范围后的 full |
| 新对话生成报告并刷新 | [report.py](../backend/analysis/report.py) 的 `interrupt` 和 [chat.py](../backend/api/chat.py) 的 `approve` | 首次返回 approval。点击确认时出现新的 HTTP 请求，但运行 ID 保持不变。恢复时中断节点会从开头重新执行 |
| 报告点拒绝 | `approval` 中的取消分支 | 没有进入逐市场查询循环，状态为 cancelled |

## 自查记录

在纸上记录一次普通查询的会话 ID、运行 ID、路由、快照日期和执行步骤。再记录一次追问。会话 ID 应保持一致，运行 ID 通常变化。审批恢复复用同一个运行 ID。把这个差别讲清楚，就能区分“持久会话”和“恢复执行”。
