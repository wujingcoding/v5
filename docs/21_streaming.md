# 21　从一次 POST 理解 SSE、取消和断线

**先做一个实验**　打开开发者工具的 Network，发送“德国比亚迪有多少家？统计口径是什么？”。选中 `chat` 请求，观察响应头 `Content-Type: text/event-stream` 和响应内容。规则模式可能在一瞬间跑完，多个步骤会一起显示。

## 一次连接，多次事件

普通 JSON 请求通常在处理完成后一次性返回。这里服务端可以在同一 HTTP 响应中陆续写入事件。SSE 是 Server-Sent Events 的简称，服务端沿一条响应流向浏览器传消息。发送提问、审批、取消都是另外的 HTTP 请求。这里需要携带 JSON 请求体，所以用 `fetch` 发送 POST，再流式读取响应。

下面是缩短后的格式示意。每条记录后面的空行标记事件结束。

```text
data: {"type":"start","run_id":"r1"}

data: {"type":"step","text":"识别意图与查询条件"}

data: {"type":"delta","text":"当前快照匹配…"}

data: {"type":"done","message":{"id":"a1","role":"assistant","content":"当前快照匹配…","result":{"status":"ok","run_id":"r1"}}}

```

| 事件 | 产生位置 | 前端动作 |
| --- | --- | --- |
| start | [chat.py](../backend/api/chat.py) 的 stream | 保存本轮 run_id，启用停止按钮 |
| step | [runtime.py](../backend/agent/runtime.py) 的 step | 替换当前阶段说明 |
| delta | perform 在保存完整结果后，每次切出最多 24 个字符 | 把文本追加到临时区域 |
| done | perform 把最终消息放入队列 | 采用完整消息，重新读取服务端记录 |
| error | 例如保存结果失败 | 显示错误，再尝试重新同步 |
| `: ping` | events 等待队列超时 | 注释帧，仅保活，不解析成业务消息 |

这里能实时观察的是图节点的执行进度。正文先落库再切片发送，**不能用这组 delta 测量模型首个 token 的延迟**。要支持真正的模型逐 token 输出，还需在模型客户端开启流式迭代，并解决草稿未校验、断线和最终落库的一致性。

## 为什么不直接对每段调用 JSON.parse

HTTP 层一次收到的字节块可能包含两条完整事件，也可能只包含一个汉字的前两个字节。[api.ts](../frontend/src/api.ts) 分两层处理。

1. `TextDecoderStream` 把连续字节解码为文本，跨块保留不完整的 UTF-8 字符。
2. 把文本拼入 `buffer`，按空行切开。保留最后一个未结束的片段，等待下个包。只提取 `data:` 行，再交给 `JSON.parse`。

[浏览器回归用例](../frontend/tests/client.mjs) 的 `send` 故意在“准”字内部把事件分两次写出。观察浏览器时，操作系统仍可能合并写入。测试还模拟了可中途停止的长连接。

## 谁真正执行任务

1. `chat` 先认证、限流并创建 Run。一次会话只允许一个活跃任务。
2. `stream` 创建 `asyncio.Queue` 和后台协程。队列里存放可展示事件，网络响应与图执行分开调度。
3. `supervise` 监控任务时限和取消标记。`invoke` 构建 LangGraph 并调用 `ainvoke`。
4. `events` 从队列取事件并 `yield` 给浏览器。暂时没有事件时会等待，这段时间事件循环可以处理其他请求。
5. `finish` 提交最终消息、运行状态与有效上下文。`done` 表示这次响应流已经得到最终消息，要看业务是否成功还需读 `message.result.status`。

## 停止、断线、审批是三件事

- **停止**　浏览器通过 `POST /api/runs/{id}/cancel` 写入取消意图。后端定期检查标记并取消协程。已经提交的外部请求或线程中的同步 SQL 可能还会执行一段时间。停止按钮会等服务端给出结果。
- **断线**　刷新页面、关闭标签页会断开响应流。服务端中的任务仍有机会处理完并提交结果。重新打开同一会话时，[useRecovery](../frontend/src/useChat.ts) 从会话目录读取 `active_run`。若还有活跃任务，前端请求 `GET /api/runs/{id}`。状态为 running 或 cancelling 时每隔约 1.5 秒再次检查，任务结束后重读消息。等待审批时停止轮询，保留确认入口。页面不会重放丢失的每一帧。进程崩溃和浏览器断网要分开排查。
- **审批**　创建跨市场报告会出现确认按钮。暂停时本次 HTTP 响应已经以 `status=approval` 结束。确认或拒绝会发起第二次 POST，路径为 `/api/runs/{id}/resume`，请求体为 `{"approved":true}` 或 `{"approved":false}`。继续使用同一个运行 ID，后端还会检查任务归属、权限、截止时间及是否重复提交。

## 故障定位

| 现象 | 先查哪里 | 可能原因 |
| --- | --- | --- |
| 一直没有 start | Network 状态码和响应正文 | 401 登录已过期，409 会话忙，429 太频繁 |
| 一次涌出所有进度 | 对比直接访问 8115 和经反向代理的响应 | 代理缓冲，或任务本身极快 |
| 有 HTTP 200 但页面显示失败 | 看 done 里的 status 与 error 事件 | 响应头发出后才发现业务错误 |
| 出现了两次相同回答 | 查看消息数组的 ID | 临时文本与正式消息重复追加，或用户发起了两次请求 |
| 审批无法继续 | 查看 resume 状态码及原 run_id | 身份或权限已变化、过期、已被另一个标签页处理 |

**练习**　在浏览器给 `decodeEvent` 加条件断点 `frame.includes("done")`，分别发送普通查询与报告请求。两者都能收到 done，比较最终的 status，以及工作流是否还在等待后续输入。
