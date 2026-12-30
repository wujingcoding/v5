# 14　V5.4　业务口径与标准查询

用户只问了一句“意大利有多少家网点”。要得到一致的答案，团队必须先规定计数单位、时间范围、数据覆盖和用户权限。负责把这些约定变成可复用代码的部分通常称为**语义层**。

## 一家网点该算几次

设想同一批次里有三条服务记录。

| 网点 ID | 服务 |
|---|---|
| A | sales |
| A | service |
| B | sales |

直接数表里的行得到 3。按物理网点将记录归并后，A 和 B 各占一行，网点数为 2，其中 1 家可以做售后，售后占比为 50%。

[models.py](../backend/warehouse/models.py) 的 `VIEW` 完成这次归并。每个分组由快照、国家、品牌和网点编号确定。下面这段表达式的含义是“只要组内存在一条售后记录，这家店就有售后能力”。

```sql
MAX(CASE WHEN d.outlet_type = 'service' THEN 1 ELSE 0 END) AS has_service
```

| 用户概念 | 单月、给定范围内的计算 | 容易犯的错误 |
|---|---|---|
| 网点数 | `COUNT(*)` | 对服务明细表直接计数 |
| 具备售后能力的网点数 | `SUM(has_service)` | 忽略销售与售后兼营的门店 |
| 售后占比 | `ROUND(AVG(has_service)*100, 2)` | 先筛出有售后的门店，导致比例总是 100% |
| 综合店数量 | `SUM(has_sales*has_service)` | 将销售门店数与售后门店数直接相加 |
| 三个月的网点趋势 | 按 `as_of` 分组，每期分别计数 | 将同一家店跨月累加，再解释成新开门店 |

项目按**品牌网点**计量，同一地址下两种品牌的记录可能分别计数。城市占比中的“全国”也只包含当前用户有权查看的品牌和数据覆盖范围。若业务要改成全国全部真实网点，需要先确认数据源的完整性和跨品牌门店主键。

## 哪些动作应该固定

[standard.py](../backend/warehouse/standard.py) 把已确定计算口径的高频问题写成可测的 SQL。在线模式仍可用模型理解自然语言，但标准查询无需模型再生成一遍 SQL。

| action | 示例 | 关键点 |
|---|---|---|
| count | 意大利有多少家网点 | 可选 `group_by_city`，保留总量 |
| list | 列出柏林的比亚迪网点 | 明细最多 50 行，单独统计匹配总数 |
| compare | 对比德国 BYD 和 MG 的网点数 | 按品牌汇总，结果按用户指定顺序排列 |
| coverage | 我能查哪些市场 | 权限与覆盖清单取交集 |
| top | 意大利网点最多的前 3 个城市 | 先聚合再排序，limit 控制排名数 |
| both | 哪些城市同时有 BYD 和 MG | 先限定两个品牌，再看城市内品牌去重数 |
| gap | BYD 和 MG 在各城市的数量差值 | 第一个品牌减第二个品牌 |
| rate | 意大利网点的售后占比 | 保留全部品牌网点作为分母 |
| trend | 德国最近三个月的网点趋势 | 按快照日期升序 |
| analysis | 哪些城市网点超过 30 家且售后占比低于 35% | 转入动态 SQL 路径 |

## 跟一遍标准查询

在 V5 根目录使用 Python 解释器执行下面的代码。它会新建本次进程专属的内存合成库。这里手写 Scope 仅用于学习，正式请求的权限来自已登录账号。

```python
from backend.warehouse import Query, Scope, Warehouse

wh = Warehouse()
scope = Scope(tenant_id="demo", countries=["IT"], brands=["BYD", "MG", "VW"])
q = Query(action="count", country_code="IT")
print(wh.run(q, scope)["count"])    # 248
by_city = wh.run(q.model_copy(update={"group_by_city": True}), scope)
print(sum(row[1] for row in by_city["rows"]))    # 248
wh.close()
```

把断点设在 [query.py](../backend/warehouse/query.py) 的 `parameters`。这里做三件事，先选出时间范围，再逐期检查国家和品牌，最后生成绑定参数。SQLAlchemy 的 `bindparam(expanding=True)` 会把列表展开成数据库驱动所需的多个参数。由此可以使用同一段语句分别查询一个品牌或三个品牌。

接着在 [store.py](../backend/warehouse/store.py) 的 `_read` 查看 `full` 及 `params`。SQL 文本描述“怎样查询”，参数描述“本次具体查哪些值”。工具返回的 `sql` 只包含外层查询，调试完整 SQL 要看这里的 `full`。

## 零、未知、无权查看

- `ok` 且数量为 0 表示该范围有数据，当前过滤条件没有匹配网点。
- `uncovered` 表示没有对应快照或授权范围内缺少所需样本。没有依据得出零。
- `forbidden` 表示所请求的国家或品牌超出账号权限。
- `clarification` 表示还需要补充条件，例如差值计算缺少第二个品牌。
- `unsupported` 表示当前能力无法可靠完成任务，或执行失败。

下一步阅读 [15　让模型识别业务字段](15_schema_linking.md)。
