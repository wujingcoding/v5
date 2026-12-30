# 02　一个问题在系统里如何流动

## 从一条输入开始

```mermaid
flowchart TD
    Browser[React 页面] -->|Cookie + JSON| API[FastAPI]
    API --> Identity[确认用户与权限]
    Identity --> DB[(应用库)]
    DB -->|上一轮条件与摘要| Graph[LangGraph]
    Graph --> Decision{本轮请求}
    Decision -->|标准指标| Standard[固定 SQL + 参数]
    Decision -->|复杂分析| Schema[检索指标和字段]
    Schema --> Candidate[生成候选 SQL]
    Candidate --> Guard[SQLGlot 检查和成本检查]
    Standard --> Read[(只读网点库)]
    Guard --> Read
    Decision -->|业务定义| RAG[知识检索]
    RAG --> Index[(Qdrant)]
    Decision -->|报告| Approval[人工确认]
    Approval <--> Saver[(检查点库)]
    Approval --> Loop[逐市场分析]
    Loop --> Standard
    Read --> Answer[答案表格和报告]
    RAG --> Answer
    Answer --> DB
    Answer -->|SSE| Browser
```

仓库已准备好 2025 年 4 月至 2026 年 3 月的月末样本。登录、查数和生成报告均不会调用旧工程的采集流程。独立实例的样本生成器相当于一个离线导入任务。

## 看目录时，先分清对象寿命

|对象|寿命|去哪里看|
|---|---|---|
|连接池、向量索引、模型客户端|Web 服务运行期间共用|[main.setup](../backend/main.py)|
|登录身份|浏览器 Cookie 对应服务端登录记录，默认 12 小时|[auth.current](../backend/api/auth.py)|
|当前执行上下文 Runtime|本次执行到结束或暂停|[runtime.py](../backend/agent/runtime.py)|
|图状态 State|本轮图执行，节点间累积，按任务保存检查点|[graph.py](../backend/agent/graph.py)|
|会话条件、摘要、原始消息、报告|独立于网页和服务进程|[models.py](../backend/database/models.py)|
|缓存|Redis 标准结果 60 秒，过期后重查|[cache.py](../backend/core/cache.py)|

`app.state` 中的模型对象可以被多个用户复用。用户的数据范围绑定到本轮 `Runtime`。若把当前用户或上次条件放到全局模型对象，并发请求就可能互相污染。

## 这些库各自负责哪一段

FastAPI 用路径匹配函数，Pydantic 检查输入结构，SQLAlchemy 管理 SQL 与事务，PyMySQL 执行对 MySQL 的同步访问。LangChain 封装模型消息和工具协议。LangGraph 管理节点、分支、循环和暂停。Qdrant 保存向量与过滤信息。React 控制页面状态，ECharts 把数据表转为图形。大部分问题不会用到所有组件。

## 第一条断点链

从 [chat](../backend/api/chat.py) 到 [start](../backend/memory/history.py)，再到 [build](../backend/agent/graph.py) 和 [Warehouse.run](../backend/warehouse/store.py)，最后回到 `finish`。注意观察同一个 `run_id` 和 `conversation_id`。前者每次新提问都会变化，后者在同一个对话里保持不变。

**练习**　直接把浏览器关掉，稍后重新登录。已提交的答案应能重新加载；如果任务执行期间整个服务被强制结束，普通执行不会自动重发。第 07 章会验证一个可恢复的特例。
