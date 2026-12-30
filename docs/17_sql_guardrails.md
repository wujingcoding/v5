# 17　V5.4　动态 SQL 的权限和执行边界

“只生成 SELECT”是一条提示词。真正的执行条件保存在 Python 校验逻辑和数据库权限中。即使规划器、检索内容或 SQL 生成器出错，后端也应限制可读范围、可执行结构和查询成本。

## 为什么要区分 Query 与 Scope

`Query` 描述用户想查什么。它来自本轮问题与历史条件，内容可能有误。`Scope` 描述账号被授权查看的市场和品牌。这个对象由登录后的服务端上下文提供，模型没有修改它的入口。

假设用户只获准查看德国 BYD，却询问意大利 MG。进入 [query.py](../backend/warehouse/query.py) 的 `parameters` 后，`allowed` 会比较请求与授权范围，返回 `forbidden`，动态 SQL 生成函数不会被调用。上游在线的意图规划和知识检索仍可能已经发生，不能把这里的检查理解为“全流程未使用模型”。

对合法请求，后端把国家、品牌和日期作为绑定参数，写入固定的公共表表达式。以下是简化示意。

```sql
WITH scoped_outlets AS (
    SELECT d.as_of, d.country_code, d.brand, d.city,
           d.outlet_id, d.has_sales, d.has_service
    FROM dealer_outlets_view d
    JOIN data_coverage c
      ON c.snapshot_id = d.snapshot_id
     AND c.country_code = d.country_code
     AND c.brand = d.brand
    WHERE d.as_of IN :dates
      AND d.country_code IN :countries
      AND d.brand IN :brands
)
SELECT city, COUNT(*) AS total
FROM scoped_outlets
GROUP BY city
LIMIT 50
```

冒号开头的是 SQLAlchemy 占位符，执行时由代码绑定。后端控制前半部分，模型只提交最后的聚合 SELECT。真实姓名和联系方式没有导入本项目。演示的门店名称和地址也只在标准明细查询中开放。

## SQLGlot 到底检查什么

SQLGlot 将 SQL 解析成抽象语法树，英文缩写为 AST。树节点可以表示表、列、聚合、排序和限制条数。检查一棵树能区分“只在 COUNT 中使用星号”和“把全部列作为输出”这两种不同语义。

[validator.py](../backend/text_to_sql/validator.py) 依次执行以下步骤。

| 函数 | 检查内容 |
|---|---|
| parse_one | 长度和复杂度上限，按 MySQL 方言解析单条 SELECT，拒绝额外语句、注释和变量 |
| check_structure | 允许的 AST 节点、单层聚合、唯一的 `scoped_outlets`，拒绝额外表、别名表、子查询、JOIN 等 |
| check_fields | 列必须来自公开目录，列别名采用简单英文标识符，常量长度和字符范围受限 |
| check_grouping | 非聚合输出列必须参与分组，禁止按网点 ID 分组 |
| validate_sql | LIMIT 缺省补为 50，显式指定时只接受 1 至 50，最后按数据库方言从 AST 重建 SQL |

用以下几行在 Python 解释器里查看一次树的结构，无需访问数据库。

```python
from backend.text_to_sql.validator import parse_one, validate_sql

sql = "SELECT city, COUNT(*) AS total FROM scoped_outlets GROUP BY city"
print([node.key for node in parse_one(sql).walk()])
print(validate_sql(sql, "mysql"))
print(validate_sql(sql, "sqlite"))
```

## 通过语法检查后还有什么

[store.py](../backend/warehouse/store.py) 的 `_read` 在执行动态查询之前检查查询计划。MySQL 使用 EXPLAIN，将估计扫描行数相加，超过 100 万时拒绝。SQLite 使用 EXPLAIN QUERY PLAN，最多允许 40 个计划节点。两项规则是本项目演示用的粗略预算，彼此无法直接换算，也不保证实际耗时。

MySQL 的动态分析会展开后端定义的聚合视图，便于只读账号执行 EXPLAIN，无需额外授予查看视图定义的权限。每次从连接池取出 MySQL 连接时设置只读事务和 3000 毫秒的 SELECT 执行预算。SQLite 使用 query_only 和周期性的进度回调检查时间。后端最多提取 50 行。LIMIT 只限制输出，不能替代扫描成本与执行时间控制。

## 企业部署前必须清楚的边界

- 本项目中各租户共享一份**公开合成**数据集，按国家和品牌限制可见范围。Scope 包含租户身份，业务合成表没有私有租户行。引入客户自有数据时，应在数据源层另行落实隔离，例如独立数据库和凭据，或对每条事实记录绑定可信租户键并加入所有授权查询。要用两个租户拥有相同市场和品牌的案例验证隔离。
- 数据库的 SELECT 授权覆盖演示业务库，市场和品牌细分由本应用执行。生产版应缩小账号权限、限制数据库网络入口，避免其他程序绕开本应用访问底表。
- 语法合法不能证明口径正确。即使一条查询符合全部规则，仍可能漏掉品牌、把分母缩小或理解错业务术语。上线前必须有人工审核过的基准结果和多维评测。

通过 `python -m pytest tests/test_warehouse.py -k "policy or scope" -q` 可单独查看权限与校验测试。

继续阅读 [18　有限重试和结果验证](18_sql_repair.md)。
