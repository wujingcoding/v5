# Dealer Atlas · 经销商数据 Agent

V5.0 到 V5.7 共用一个应用，前后端和数据库只需配置一次。八个阶段各有独立的实验脚本和验收用例。第一次打开请看 [00 学习路线与完整目录](docs/00_roadmap.md)，然后运行 [5.0 身份实验](stages/v5_0.py)。

用户问「意大利有多少家网点」，系统按授权范围查快照。继续问「其中哪些城市网点超过 30 家且售后占比低于 35%」，进入聚合分析。再问「售后占比怎么算」，检索业务定义。要求跨市场报告时，先展示范围和预计查询次数，批准后才生成报告。

所有数据为合成样本。意大利最新一期有 **248 家**，仅用于核对开发环境。V5 不会实时抓取网页，也不需要原有项目的库、账号或密钥。

## 在这台 Windows 机器上开始

在 VS Code 里用「打开文件夹」选中 `v5_enterprise_agent`。已经安装好依赖时可直接按 F5，选择「V5 分阶段实验」和阶段号。也可以新建 PowerShell 终端，从这里执行下方命令。学习实验使用临时数据，退出后清理，不需要启动 Web 或 MySQL。

```powershell
$env:PYTHONUTF8 = "1"
.\.venv\Scripts\python.exe -m stages
.\.venv\Scripts\python.exe -m stages 5.0 --demo
.\.venv\Scripts\python.exe -m stages 5.1 --demo
```

换电脑或还没有 `.venv` 时，先按 [01 环境安装](docs/01_setup.md) 安装 uv、Node.js 和 MySQL 8 服务端程序，在本目录执行以下三行。

```powershell
uv sync --locked --python 3.11 --system-certs
npm.cmd ci --prefix frontend
npm.cmd run build --prefix frontend
```

## 启动完整应用

这一组使用你的项目专属 MySQL 8 进程，默认 `127.0.0.1:33405`。首次创建库和 12 期合成数据。不要将已有业务数据库的连接粘贴进来。

```powershell
$env:PYTHONUTF8 = "1"
$env:V5_DB = "mysql"
.\.venv\Scripts\python.exe -m backend.warehouse.instance start
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8115
```

打开 [应用](http://127.0.0.1:8115/) 自行注册学习账号。可在 [API 文档](http://127.0.0.1:8115/docs) 查看请求结构。前端由 FastAPI 直接托管。若已在运行，不要重复启动第二个进程。开发前端看 [03](docs/03_frontend.md)。结束时在运行窗口按 Ctrl+C，再关闭自己的教学实例。

```powershell
.\.venv\Scripts\python.exe -m backend.warehouse.instance stop
```

暂时缺少 MySQL 时可设置 `$env:V5_DB="sqlite"`，只运行 Uvicorn 那一行。SQLite、Windows MySQL 和 Docker 模式有独立的账号和记录。换模式后不用原账号判断是否丢失记忆。未配置数据库模式时使用 SQLite。

## 八个阶段怎么学

|阶段|独立实验|重点阅读|通过标准|
|---|---|---|---|
|5.0|[身份与服务](stages/v5_0.py)|[FastAPI 入口](backend/main.py)|退出后同一路径返回 401|
|5.1|[持久记忆](stages/v5_1.py)|[会话事务](backend/memory/history.py)|重新登录能追问，另开话题不会误继承|
|5.2|[问答路由](stages/v5_2.py)|[工作流](backend/agent/graph.py)|能解释澄清、查询、拒答为何走不同节点|
|5.3|[RAG](stages/v5_3.py)|[检索](backend/rag/service.py)|网点数来自数据库，定义能回到原文|
|5.4|[动态 SQL](stages/v5_4.py)|[仓库](backend/warehouse/store.py)|能看出固定查询和自由组合聚合的差异|
|5.5|[任务编排](stages/v5_5.py)|[报告流程](backend/analysis/report.py)|确认前零次数据查询，批准后分批分析|
|5.6|[图表与交付](stages/v5_6.py)|[报告接口](backend/api/reports.py)|能下载报告、核对表格并评价|
|5.7|[权限与评测](stages/v5_7.py)|[离线评测](evaluation/run.py)|限制不同用户可见范围，运行回归集|

例如 `python -m stages 5.4 --demo` 展示真实请求结果和 SQL。去掉 `--demo` 运行该阶段验收。`python -m stages all --demo` 依次展示八个实验。本文后续简写的 `python` 都指 V5 自己的 `.\.venv\Scripts\python.exe`。

## 模型、向量服务和部署

- 默认 `AGENT_MODE=demo`。无需联网调用模型。规则识别和离线 SQL 组合器只能处理示例覆盖的问法。[08](docs/08_langchain.md) 说明如何启用 Qwen，[16](docs/16_text_to_sql.md) 介绍模型生成候选 SQL。
- 默认本地 Qdrant、哈希向量加词法检索。学习语义相似度时按 [13](docs/13_混合检索与向量模型.md) 切换至 BGE 或嵌入接口。
- [19](docs/19_deep_agents.md) 和 [20](docs/20_mcp.md) 介绍 Deep Agents、子任务和 MCP。它们是可选报告扩展，固定查询不需要启用。
- [22 Redis](docs/22_redis.md)、[24 观测与审计](docs/24_tracing.md)、[25 评测](docs/25_离线评测.md)、[26 容器部署](docs/26_docker.md)。容器与本机实例二选一，避免 8115 端口冲突。
- 仅在 V5 根目录将 `.env.example` 复制为 `.env`。不要提交 `.local`、`.env`、登录 Cookie 或模型密钥。在线模式会把当前任务相关内容交给你配置的服务，学习时只使用模拟资料。

## 回归和边界

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m evaluation.run
.\.venv\Scripts\ruff.exe check backend tests stages evaluation
```

默认测试在临时数据库进行。如要验证本项目新建的 MySQL，先完成迁移，在独立终端设置 `$env:TEST_NEW_V5_MYSQL="1"` 与 `$env:V5_TEST_MYSQL="1"` 后执行 pytest。该选项会留下测试账号与模拟会话。`.github/workflows/ci.yml` 假定 V5 自身是仓库根目录，放在父项目内不会自动触发。

前端构建后，可用 `npm.cmd run check --prefix frontend` 运行带模拟接口的浏览器测试。仅在本机独立的 V5 演示服务运行于 8115 时，执行 `node frontend/tests/live.mjs` 进行真实前后端联调。后者会注册随机学习账号、上传一段合成文本、下载报告并退出。脚本依赖已安装的 Chrome。

这是可运行的企业场景练习项目。所有组织使用同一个公共合成网点目录，按国家和品牌授权。真实客户上线前还需独立的数据接入、实际租户事实隔离、身份接入、密钥与 TLS、备份与删除策略、负载和安全验证。重启可以恢复已提交的历史和等待批准的任务，执行到一半的任务没有自动重投队列。
