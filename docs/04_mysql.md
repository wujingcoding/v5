# 04　V5.0　独立 MySQL 实例与业务快照

读完以后，你应该能说清楚为什么刷新页面还有聊天记录、为什么模型不能修改业务数据、为什么相同问题在不同月份会得到不同数字。

## 先分清四类数据

| 用途 | Windows 独立实例中的库 | 连接账号 | 使用者 |
|---|---|---|---|
| 应用数据 | `dealer_v5_app` | `v5_app` | 应用服务保存账号、会话等业务对象 |
| 网点数据 | `dealer_v5_data` | `v5_data` | Warehouse 只读查询，只授予该库的 SELECT |
| 图的检查点 | `dealer_v5_checkpoint` | `v5_checkpoint` | LangGraph 保存工作流进度 |
| 独立测试空间 | `dealer_v5_test` | `v5_test` | 预留给测试，默认仓库测试在内存里运行 |

应用数据和检查点是两种持久化需求。用户想重新打开一段对话，查询的是会话和消息。工作流暂停等待审批，需要恢复的是图里已经执行到哪一步。网点事实由采集或导入程序另行提供。V5 用合成样本模拟导入完成的结果，问答过程不会访问真实采集库。

本地默认模式把前三项分别放进 `.local/app.sqlite`、`.local/outlets.sqlite` 和 `.local/graph.sqlite`，无须先安装 MySQL。仅在单元测试等场景直接写 `Warehouse()` 时，网点数据默认在内存中，关闭即释放。两种模式的数据相互独立，切换后不会自动迁移已有聊天记录。

## 在 Windows 上启动专用实例

1. 在 V5 项目根目录打开 PowerShell。先按项目首页安装 Python 和项目依赖。确认存在 `.venv\Scripts\python.exe`。
2. 准备 MySQL 8 服务端。已安装时执行 `Get-Command mysqld` 检查路径。仅有 MySQL Workbench 客户端还不够。缺少时可从 [MySQL Community Server 下载页](https://dev.mysql.com/downloads/mysql/) 选择 Windows ZIP，解压到自己可写的目录，找到含 `mysqld.exe` 的 `bin` 子目录。无需配置系统服务。
3. 以下命令中的第一行只在无法找到 mysqld 时需要执行，示例路径要改成自己的解压路径。端口 33405 是项目默认值。若已被占用，请在**第一次** config 时换成其他空闲高位端口。

```powershell
$env:Path = "D:\tools\mysql-8.4\bin;" + $env:Path
Get-Command mysqld
.\.venv\Scripts\python.exe -m backend.warehouse.instance config --port 33405
.\.venv\Scripts\python.exe -m backend.warehouse.instance start
.\.venv\Scripts\python.exe -m backend.warehouse.instance status
$env:V5_DB = "mysql"
```

看到 `V5 MySQL 运行中 33405`，说明这次连接通过了数据目录与 PID 文件检查。在**同一个终端**按项目首页完成应用初始化并启动服务。环境变量只影响当前 PowerShell 及后续创建的子进程。需要长期使用时，在 V5 自己的 `.env` 中设置 `V5_DB=mysql`。已经运行的应用要重新启动才能读取新配置。

数据库客户端请选择 TCP，主机填 `127.0.0.1`，端口填配置中的端口，数据库填 `dealer_v5_data`，用户名填 `v5_data`。首次配置生成随机密码，保存在本机 `.local/instance.json` 的 `data` 字段。只在本机查看，切勿将文件内容或连接 URL 贴到聊天、日志或版本库。

关闭时先停止 Web 服务，再执行以下命令。

```powershell
.\.venv\Scripts\python.exe -m backend.warehouse.instance stop
```

`instance.py` 仅管理项目目录中的 MySQL 进程。首次初始化把本地数据放进 `.local/mysql`，通过临时脚本创建账号和库，成功后移除脚本。后续启动沿用原来的口令和数据。配置文件存在时，再次运行 config 不会自动改端口或重设密码。端口冲突、PID 异常或启动失败时，先查看 `.local/mysql.log`，不要删除数据目录或终止同机其他 MySQL 服务。

## 从数据表看到问题答案

| 对象 | 一行代表什么 | 用它回答的问题 |
|---|---|---|
| `data_snapshots` | 一个采集批次及其快照日期 | 数据截至哪一天 |
| `data_coverage` | 某批次下的一个国家与品牌组合 | 这个范围是否有样本 |
| `dealer_outlets` | 某月某品牌的一家网点的一项服务 | 能销售还是能维修 |
| `dealer_outlets_view` | 某月某品牌的一家物理网点 | 实际有多少家店 |
| `scoped_outlets` | 这次请求可见的网点 | 用户这次能看哪些数据 |

最后一项是每次查询临时构造的 CTE，即 `WITH 名称 AS (...)` 定义的公共表表达式。它只在本次 SQL 中存在。在数据库客户端直接写 `SELECT * FROM scoped_outlets` 会报表不存在。

[models.py](../backend/warehouse/models.py) 使用 SQLAlchemy Core 的 Table 和 Column 描述数据表。[seed.py](../backend/warehouse/seed.py) 生成 2025 年 4 月至 2026 年 3 月的 12 期月末快照，包含德国、法国、意大利、西班牙和 BYD、MG、VW 三个品牌。重复初始化发现已有快照时保留现有样本。PyMySQL 负责实际与 MySQL 通信，SQLAlchemy 管理连接池、参数绑定和结果读取。这里不需要为每条网点数据创建 ORM 实例。

在新建的 V5 合成库中可以用下面的 SQL 验算最新一期意大利数量，完整授权时应得到 **248**。这是演示值，不能作为实际市场报告使用。

```sql
SELECT COUNT(*) AS total
FROM dealer_outlets_view
WHERE country_code = 'IT' AND as_of = '2026-03-31'
```

## 调试练习

在 [store.py](../backend/warehouse/store.py) 的 `Warehouse.__init__` 检查 `self.dates` 和 `self.as_of`。问一次“意大利有多少家网点”，在 `Warehouse.run` 查看 `query`、`scope` 和 `params`。保持用户不变，再问“最近三个月每个月呢”，观察一个日期何时变成三个。

用下面的测试在同一套数据上比对 SQLite 与 MySQL。第一条默认走内存测试。若选择 MySQL，测试还会核对 V5 专用目录和 PID，不需要提供其他数据库账号。

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_warehouse.py -q
$env:V5_TEST_MYSQL = "1"
.\.venv\Scripts\python.exe -m pytest tests/test_warehouse.py -q
Remove-Item Env:V5_TEST_MYSQL
```

迁移到新机器时，复制代码、依赖锁文件和示例配置，重新安装依赖、初始化实例和应用即可复现样本。不要把 `.local`、`.env` 或 `.venv` 打包进仓库。这条路径会得到一份全新的教学环境。如需延续旧会话，应单独设计经过授权的应用数据备份与恢复流程。

继续阅读 [14　指标定义与标准查询](14_metrics.md)。
