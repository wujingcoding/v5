# 03　从登录页到第一条提问

**学习目标**　你能用浏览器解释一件事。按下回车时，哪些数据由前端发出，服务端怎样知道你是谁，又把答案存在哪里？

## 先分清几个角色

| 位置 | 做什么 | 从哪里开始读 |
| --- | --- | --- |
| 浏览器 | 展示登录表单、对话、图表、文件列表，发送 HTTP 请求 | [index.html](../frontend/index.html) |
| React | 根据状态变化更新页面。例如 `me` 从空值变成当前用户后，登录表单切换为工作区 | [main.tsx](../frontend/src/main.tsx) |
| TypeScript | 写代码时检查消息形状和组件参数。它不能保证服务器实际返回的内容正确 | [api.ts](../frontend/src/api.ts) |
| Vite | 开发时提供页面和热更新，构建时输出可发布的 HTML、CSS、JS 文件 | [vite.config.ts](../frontend/vite.config.ts) |
| Uvicorn 与 FastAPI | Uvicorn 监听 HTTP 端口，FastAPI 按路径和方法把请求交给对应 Python 函数 | [main.py](../backend/main.py) |
| LangGraph | 把一次提问编排成多个节点，根据中间结果决定下一步 | [graph.py](../backend/agent/graph.py) |

## 跑起来有两种方式

以下命令在 Windows PowerShell 执行。先按项目总指南完成 V5 独立环境、迁移和合成快照初始化。Node.js 建议使用 22.12 或更高版本，安装后重开终端。用 `node --version` 和 `npm.cmd --version` 检查。如果终端报 npm.ps1 执行策略限制，直接使用 `npm.cmd`。

### A　只启动一个对外服务

从 V5 根目录执行。

```powershell
Set-Location .\frontend
npm.cmd ci
npm.cmd run build
Set-Location ..
uv run uvicorn backend.main:app --host 127.0.0.1 --port 8115
```

打开 [本地工作区](http://127.0.0.1:8115/)。`npm ci` 按锁文件安装依赖，适合换机器后重建。`npm run build` 先做类型检查，再写入 `frontend/dist`。FastAPI 在创建应用时检查这个目录是否存在，存在就先注册 API、再把静态目录挂到根路径。打开网址时，浏览器下载 HTML，按 HTML 中的引用继续加载 JS 和 CSS，最后由 React 画出页面。

**常见误解**　点击网址只会发送请求。若没有进程监听 8115，浏览器会显示无法连接。若后端启动时尚未构建前端，根路径可能返回 404。先构建并重启后端即可。

### B　边改前端边调试

保留 8115 的后端。在另一个终端从 V5 根目录运行。

```powershell
Set-Location .\frontend
npm.cmd ci
npm.cmd run dev
```

已经完成前端安装可以跳过 `npm.cmd ci`。打开 Vite 终端打印的地址，通常是 [开发页面](http://127.0.0.1:5173/)。页面代码仍然调用相对地址 `/api/...`。Vite 会把请求转给 8115，浏览器只需要面对一个来源。改完 TSX 后开发页自动更新，已构建的 8115 页面要重新构建才能看到改动。不要双击 HTML，也不要把模型密钥写到 `VITE_*` 变量里。

## 浏览器亲手验证

1. 打开浏览器开发者工具的 Network，勾选 Preserve log，选择 Fetch/XHR，刷新页面。
2. 首次访问的 `GET /api/me` 可能返回 401，页面显示登录表单。在“首次使用？创建账户”创建实验账号，密码长度 10～128 个字符。注册会创建一个独立组织。
3. 找到 `POST /api/auth/register`。成功响应带有当前用户资料。登录凭据通过 HttpOnly Cookie 交给浏览器管理。不要截图或分享登录请求体和 Cookie。
4. 新对话点击“网点与口径”。观察 `POST /api/conversations` 先创建会话，之后 `POST /api/chat` 只发送问题和会话 ID。
5. 展开答复里的“查看执行详情”。核对真实的执行步骤，看看数据库结果与统计口径引用如何出现在同一条消息。
6. 追问“只看柏林呢？”，再刷新。定位 `GET /api/conversations/{id}/messages`，核对服务端返回的消息数组。继续追问“那法国呢？”，应切换市场并清掉上一轮的城市。
7. 在搜索框输入正文里有、标题里没有的内容。前端等待约 250 毫秒再发送 `GET /api/conversations?search=...`，后端在当前账号的标题和历史内容里查找。

## 一个请求经过哪些文件

```mermaid
sequenceDiagram
    participant B as 浏览器
    participant F as FastAPI
    participant G as LangGraph
    participant D as 业务库与知识库
    B->>F: POST /api/chat，带 Cookie 与会话 ID
    F->>F: 验证身份、会话归属、互斥与限流
    F-->>B: start 事件携带 run_id
    F->>G: 把本轮问题、上次条件与摘要传给图
    G-->>B: 经事件队列发送步骤
    G->>D: 查数量或检索口径
    D-->>G: 表格、快照或证据
    G->>F: 返回 reply
    F->>F: 提交消息与任务状态
    F-->>B: delta 与 done
    B->>F: 重读消息与会话目录
```

前端查找顺序是 [Thread.tsx](../frontend/src/Thread.tsx) 的 `Composer`、[useChat.ts](../frontend/src/useChat.ts) 的 `submit`、[api.ts](../frontend/src/api.ts) 的 `stream`、[Answer.tsx](../frontend/src/Answer.tsx) 的 `Answer`。TSX 允许在 TypeScript 函数里描述界面。Hook 是 React 用来组织状态与副作用的函数，项目里的 `useChat` 把网络处理和会话选择集中在一起。

## 刷新为什么不丢记录

| 内容 | 位置 | 有什么用 |
| --- | --- | --- |
| 登录凭据 | 浏览器 Cookie，服务端保存令牌摘要和过期时间 | 让后端知道当前身份 |
| 上次打开的会话 ID | 当前来源下的 localStorage，键为 `atlas:active:用户ID` | 刷新后定位到上次选中的会话 |
| 对话、历史消息、结构化条件与摘要 | 服务端应用数据库 | 重建界面，支持追问 |
| 用户明确添加的长期记忆 | 服务端保存原文并建立向量索引 | 通过检索找回和问题相关的内容 |
| 图运行检查点 | 服务端按运行 ID 保存 | 报告审批后从暂停位置继续 |

换浏览器后重新登录，可以从服务端列表找回历史记录。新建对话会清空本次查询上下文，仍会保留个人设置里保存的默认品牌。删除对话会连同关联报告和反馈一起删除。用测试账号体验这一操作。

## 独立验证前端

在 `frontend` 运行 `npm.cmd run build` 和 `npm.cmd run check`。后者使用 Playwright Core 驱动已安装的 Chrome，在临时本机端口运行编译产物并模拟接口。若只有 Edge，可以先执行 `$env:CHANNEL='msedge'`。测试覆盖注册、刷新、图表、取消、审批、反馈、知识库、个人记忆和移动端导航。它验证浏览器行为。真实后端、数据库、模型和向量召回还需要分别验证。

## 用真实本地接口联调

确认 8115 正在运行本项目的独立合成数据服务，并选择规则模式。进入 `frontend` 后可执行 `node tests/live.mjs`。此脚本注册随机测试账号，实际写入该账号的对话、报告、反馈、记忆和一份测试文档，并验证退出后重新登录恢复。数据保留在当前测试实例。只想验证界面时，用前面的 `npm.cmd run check` 即可。
