# 26　V5.7　用 Docker Compose 启动完整服务

本节使用 Linux 容器，在一台机器上启动前端、FastAPI、MySQL 8、Redis 和 Qdrant。启动后的访问地址默认为 [http://127.0.0.1:8115](http://127.0.0.1:8115)。只需要浏览器访问这个端口，MySQL、Redis 和 Qdrant 仅连接 Compose 内部网络。

容器模式使用自己的数据卷，独立于 Windows 上的 33405 实例及本地 SQLite 文件。新环境没有原有账号或对话。默认使用合成网点数据、离线规则和本地哈希向量编码，无须模型密钥，适合先验证服务之间是否连通。

## 1　首次启动

准备带 Compose 插件的 Docker Engine 或启用 Linux 容器的 Docker Desktop，另需 Python 3.11 及以上。主机上的 Python 只用于生成随机凭据，脚本不依赖第三方库。构建时需要能够拉取基础镜像、npm 包和 Python 依赖。检查 `docker compose version` 后，在含有 [compose.yaml](../compose.yaml) 的 V5 根目录执行。

```bash
python docker/configure.py
docker compose config --quiet
docker compose up --build -d
docker compose ps -a
```

Linux 主机只有 `python3` 命令时，把第一行改为 `python3 docker/configure.py`。Windows PowerShell 也可使用 `.\.venv\Scripts\python.exe .\docker\configure.py`。在受控网络中，先确认 Docker、PyPI、npm 镜像来源和证书配置已获准使用。

第一条命令在 `.local/docker` 生成本项目的随机凭据与服务配置。重复执行保留已有文件。文件缺失时脚本会停止，避免生成与现有 MySQL 数据卷不匹配的新密码。Linux 下脚本把上级私有目录权限设为 0700，Windows 请确保项目目录仅授权自己访问。该目录包含明文密钥，勿提交或随项目转发。

第二条只检查 Compose 配置能否解析。第三条才会构建镜像、初始化数据卷和启动服务。本项目交付时完成了 Compose 静态配置验证，未实际下载镜像或启动这套容器。首次在自己的 Docker 环境运行时需完成下面的健康检查。

| 服务 | 成功状态 | 它负责什么 |
|---|---|---|
| mysql | healthy | 持久化应用表、网点仓库、工作流检查点 |
| init | Exited (0) | 一次性执行应用表迁移，按需初始化合成数据 |
| redis | healthy | 保存短期缓存和限流计数 |
| qdrant | running | 持久化向量索引，API 启动前会携带密钥确认其就绪 |
| api | healthy | 在同一个端口提供网页和 API |

如果 `init` 显示退出码 0，表示初始化已完成。查看故障时可以分别运行以下命令，分享日志前先去掉个人信息及凭据。

```bash
docker compose logs --tail=80 init
docker compose logs --tail=80 api
docker compose logs --tail=80 mysql redis qdrant
```

## 2　看懂启动顺序

```mermaid
flowchart TD
    Source[Frontend 源码] --> Node[Node 执行 npm ci 和 build]
    Node --> Dist[静态目录 frontend/dist]
    Lock[uv.lock] --> Python[uv sync 安装 Python 依赖]
    Python --> Image[非 root 应用镜像]
    Dist --> Image
    MySQL[MySQL 首次建库与授权] --> Init[init 执行迁移及样本导入]
    Image --> Init
    Init --> Web[FastAPI 与前端]
    Redis[Redis 认证与健康检查] --> Web
    Qdrant[Qdrant 认证与集合检查] --> Web
    Web --> Browser[浏览器访问本机 8115]
```

[Dockerfile](../Dockerfile) 分三阶段构建。Node 负责 TypeScript 检查和编译，依赖阶段用 `uv sync --locked --no-dev` 安装锁定的运行环境，最后的镜像复制 Python 虚拟环境、后端、知识库、迁移脚本和编译好的网页。运行时不需要 Vite 开发服务器。FastAPI 将 `frontend/dist` 挂载到根路径，浏览器使用相对地址 `/api/...` 请求后端。

[configure.py](../docker/configure.py) 生成 MySQL 首次建库脚本和各服务专用的口令。[MySQL 官方镜像初始化说明](https://github.com/docker-library/docs/tree/master/mysql#initializing-a-fresh-instance) 中的初始化目录用于全新数据卷。后续启动已有数据卷时不会重新创建账号。服务凭据通过 [Compose secrets 文件挂载](https://docs.docker.com/compose/how-tos/use-secrets/) 提供，配置文件和口令不进入应用镜像。[Qdrant 环境配置](https://qdrant.tech/documentation/ops-configuration/configuration/) 通过挂载的 production.yaml 启用 API 密钥。

[entrypoint.py](../docker/entrypoint.py) 根据命令选择职责。

| 容器 | 挂载的数据库角色 | 允许的职责 |
|---|---|---|
| mysql | root 及首次授权文件 | 初始化本机内部数据库 |
| init | v5_migrate、v5_seed | 只管理各自负责的应用库或网点库 |
| api | v5_app | 应用表的增删改查 |
| api | v5_data | 只读取网点仓库 |
| api | v5_checkpoint | 保存与恢复检查点，允许框架在该库内建立及升级表结构 |

应用连接地址使用服务名 `mysql`、`redis` 和 `qdrant`，端口分别为 3306、6379 和 6333。容器里的 127.0.0.1 指向该容器本身，所以不应把 Windows 本机的数据库连接地址复制到容器。Compose 在 api 和 init 中都显式设置 `V5_DB=external`，由启动脚本提供三个地址。迁移过程仅连接应用库，初始化容器中的检查点地址没有口令，检查点表由应用启动时创建。`V5_DB=mysql` 仅适用于 Windows 专用实例助手。

## 3　用浏览器验收

1. 打开首页并注册一个新账号。创建新会话，查询“意大利有多少家网点”。在完整授权、无品牌偏好、最新合成快照下应得到 248 家。
2. 继续问“其中售后占比是多少”，再刷新网页，重新打开该会话，检查问题与回答是否仍在。
3. 新开会话，问“意大利网点数量超过30家且售后占比低于35%的城市”。完整授权时应看到博洛尼亚、33 家和 33.33%。
4. 用“网点如何去重”测试知识检索，检查是否附带资料出处。
5. 在无进行中任务时执行 `docker compose restart api`。待 API 恢复 healthy 后重新登录并检查会话。MySQL 和 Qdrant 使用命名数据卷，Redis 缓存按可重建数据处理，未开启持久化。

## 4　可选设置

Compose 只将明确列出的变量传入 API。可以将以下非敏感选项写在 V5 根目录的 `.env` 中，更新后运行 `docker compose up -d --force-recreate api`。更改端口后按新端口访问。

| 变量 | 默认值 | 说明 |
|---|---|---|
| ATLAS_PORT | 8115 | 宿主机访问端口。已运行本地服务时可改为 8116 |
| ATLAS_MODE | demo | 改为 qwen 后通过配置的网关调用模型 |
| ATLAS_QWEN_URL | 空 | 网关的 OpenAI 兼容基础地址，须可从 API 容器访问 |
| ATLAS_QWEN_MODEL | aiyy-dashscope/qwen-plus | 以网关实际部署的模型名为准 |
| ATLAS_PLAN_FORMAT | tool | 不支持工具调用时可换成 json |
| ATLAS_SECURE_COOKIE | 0 | 本机 HTTP 使用 0，接入 HTTPS 反向代理后改为 1 |

启用在线模式前，将自己的模型密钥单独写入 `.local/docker/qwen_key`，文件中只放密钥正文，使用无 BOM 的 UTF-8。不要在终端命令、镜像或 Compose 配置中写入实际密钥。模型可能收到本次问题与部分检索资料，请先确认网关符合你的数据处理要求。离线模式下该文件保持为空即可。更换挂载文件后建议重新创建 API 容器。

## 5　停止、重新启动与迁移

临时暂停使用 `docker compose stop`，恢复使用 `docker compose start`。需要重建服务时用 `docker compose down` 后重新 `docker compose up --build -d`。**不要随意追加清理数据卷的参数**，否则账号、历史和向量索引可能丢失。

移到新机器只需重建教学样本时，复制代码和锁文件，并在新目录按首次启动流程生成新凭据。需要保留历史时，应另外备份 MySQL、Qdrant 及对应密钥，并在隔离环境验证恢复。多套实例共存要分别指定不同的 Compose 项目名、端口和私有凭据目录。

这份部署面向单机学习和联调。对外服务还需配置域名与 HTTPS、反向代理、安全的秘密管理、数据备份、监控告警和访问边界。默认不会向局域网发布任何端口。
