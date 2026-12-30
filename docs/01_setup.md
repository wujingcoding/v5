# 01　Windows 安装与迁移

## 最少依赖

|你想运行什么|需要什么|为什么|
|---|---|---|
|八个阶段的离线实验|uv 和 Python 3.11|uv 按锁文件准备解释器与依赖|
|浏览器工作区|再安装 Node.js 22.12+ 与 npm|把 TypeScript、React、图表打包成静态网页|
|项目独立 MySQL|再准备 MySQL Server 8 的 bin 目录|启动专属 mysqld 进程，与现有系统服务分开|
|整套容器|Docker Desktop、Compose、Python|[第 26 章](26_docker.md) 提供独立部署路径|

Windows 可以用 `winget install --id astral-sh.uv -e` 安装 uv，从 [Node.js](https://nodejs.org/) 安装受支持的 LTS 版本。MySQL 采用 [第 04 章](04_mysql.md) 的 ZIP 方式。重开终端，用 `uv --version`、`node --version`、`npm.cmd --version`、`Get-Command mysqld` 逐项检查。

## 第一次安装

```powershell
Set-Location D:\pycharmproject\dealer_data_agent\v5_enterprise_agent
$env:PYTHONUTF8="1"
uv sync --locked --python 3.11 --system-certs
.\.venv\Scripts\python.exe -m stages 5.0 --demo
npm.cmd ci --prefix frontend
npm.cmd run build --prefix frontend
```

`uv.lock` 固定 Python 依赖，`frontend/package-lock.json` 固定前端依赖。`--system-certs` 让 uv 使用系统证书信任设置。遇到证书问题先配置组织认可的证书。若出现 `No module named backend`，先检查当前目录能否看到 `backend`、`stages` 和 `pyproject.toml`。

## VS Code 两个启动方式

1. 用「打开文件夹」单独打开 V5 根目录，安装 Python 和 Python Debugger 扩展，在「Python: Select Interpreter」选择 `.venv\Scripts\python.exe`。
2. 选择「运行和调试 → V5 分阶段实验」，F5 后选 5.0。该配置每次从干净样本开始，适合读代码。按 F10 单步执行，F11 进入函数，Shift+F11 退出当前函数。
3. 选择「V5 网页与后端」会先启动独立 MySQL 并运行 Alembic。完成前端构建后访问 [本地页面](http://127.0.0.1:8115/)。要调试网页请求，在 `backend/api/chat.py` 中的 `chat` 下断点。调试器暂停时请留意任务超时。
4. 红色停止按钮只终止 Web 服务。通过「终端 → 运行任务 → V5 MySQL 关闭」结束独立数据库。任务定义见 [tasks.json](../.vscode/tasks.json)，调试定义见 [launch.json](../.vscode/launch.json)。

## 另一台机器如何复现

只复制 V5 源码、迁移、知识、锁文件、评测和文档。排除 `.env`、`.venv`、`.local`、`node_modules`、`dist`、测试截图与缓存。执行本章安装和[首页](../README.md)启动命令，随机密码将重新生成。新机器有相同的教学快照和全新的用户空间。要迁移历史，须单独设计授权的数据库备份、导入和向量重建，切勿复制运行中的 MySQL 数据目录。

## 容易混淆的几个开关

- 默认实验不发送外部模型请求。只有在独立的 `.env` 中切换 `AGENT_MODE=qwen` 才使用 [08](08_langchain.md) 的模型。
- PowerShell 的 `$env:V5_DB` 仅对当前窗口和子进程生效。VS Code 网页调试预设为 mysql。用不同启动方式前先确认选的是同一模式。
- 加载顺序为进程环境、V5 的 `.env`、默认值。没有配置时文件模式会把数据放在本项目 `.local`。`V5_DB=external` 专供显式提供三个连接地址的容器环境。
- `8115` 是 HTTP 端口，`33405` 是 MySQL 端口。若看到 `address already in use`，先查已有实例，不要停止不属于自己的服务。
