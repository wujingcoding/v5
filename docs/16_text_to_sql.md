# 16　V5.4　从自然语言到一条可执行的 SQL

此前你问过一个关键问题。如果四种分析动作已经写好了 SQL，为什么还要调用模型生成 SQL？V5 把这两条路径分开。判断依据是**是否已经存在经过验证、口径完全匹配的标准查询**。

| 路径 | 以什么决定 SQL 结构 | 适用情况 |
|---|---|---|
| 标准查询 | Python 根据 action 和少量选项选择固定结构 | 高频指标、明细、排名、趋势 |
| 在线动态分析 | 模型依据自然语言、字段和指标生成聚合 SQL，后端验证并执行 | 新的分组、表达式、条件组合 |
| 离线动态示例 | Python 从问题提取维度、阈值、指标和排序，组合为 SQL | 没有模型账号时学习调用链 |

## 看一次完整分析

使用拥有意大利和三个品牌访问权的账号，开启新会话，确保没有默认品牌偏好，输入以下问题。

> 意大利网点数量超过30家且售后占比低于35%的城市

第一步，[planner.py](../backend/agent/planner.py) 提取国家、任务类型和附加条件。在线规划器提交 `Decision`，离线规划器用规则。合并上下文后，最关键的是 `action="analysis"` 和 `country_code="IT"`。不能在此时把门店过滤成只有售后门店，否则后续占比将失去正确分母。

第二步，[graph.py](../backend/agent/graph.py) 中的 `dynamic` 获取检索资料，把原始问题和计划交给 `Warehouse.analyze`。原始问题依然要保留，因为 Query 中没有“网点总数阈值”和“售后占比阈值”两个固定字段。

第三步，[generator.py](../backend/text_to_sql/generator.py) 生成候选。在线分支的核心调用可以在下面这一行设置断点。

```python
candidate = await ask(PROMPT, data, Candidate, "submit_sql")
```

`Candidate` 是 Pydantic 定义的返回外壳，只有一个最长 2000 字符的 `sql` 字段。函数名 `submit_sql` 告诉模型按这个结构提交结果。提交函数与执行数据库操作分属两个步骤，模型并未获得数据库连接。它可以自行决定选择哪些列、是否使用条件聚合、怎样分组、是否加入 HAVING 和怎样排序。

下面是这一问题的一种正确写法。离线演示也能组合出等价查询。

```sql
SELECT city,
       COUNT(*) AS total,
       ROUND(AVG(has_service) * 100, 2) AS pct
FROM scoped_outlets
GROUP BY city
HAVING COUNT(*) > 30 AND AVG(has_service) * 100 < 35
ORDER BY total DESC, city ASC
```

- `GROUP BY city` 将意大利网点分到各自城市。
- `WHERE` 作用于明细行，`HAVING` 作用于聚合后的组。这里的条件要等每个城市统计完成后才能判断。
- `ROUND` 用于展示。筛选时仍采用原值，避免临界点因提前四舍五入而改变结果。
- 第二个排序键 `city` 让网点数相同的城市也有明确顺序。

第四步，校验器重建 SQL 并补充 LIMIT，后端加上经过权限控制的 `scoped_outlets`。数据库执行后，2026-03-31 合成样本应得到下表。

| 城市 | 网点数 | 售后占比 |
|---|---:|---:|
| 博洛尼亚 | 33 | 33.33% |

把阈值改成“超过5家且售后占比低于50%”，结果应为都灵、博洛尼亚、罗马、佛罗伦萨四行。若看到了不同数量，先检查品牌偏好、对话继承条件、快照和账号权限。

## 手动跳过网页，观察仓库层

下面示例只在新的内存合成库中执行，适合先理解 Python 调用顺序。在 V5 根目录运行 Python 解释器后粘贴。

```python
import asyncio
from backend.warehouse import Query, Scope, Warehouse

wh = Warehouse()
scope = Scope(tenant_id="demo", countries=["IT"], brands=["BYD", "MG", "VW"])
plan = Query(action="analysis", country_code="IT")
question = "意大利网点数量超过30家且售后占比低于35%的城市"
result = asyncio.run(wh.analyze(question, plan, scope))
print(result["mode"], result["sql"], result["rows"])
wh.close()
```

输出 `offline` 表明没有调用模型。同步数据库操作通过 `asyncio.to_thread` 放到线程池执行，等待 I/O 时事件循环可继续处理其他请求。

## 如何证明在线分支具有自由度

试着分析“按城市判断是否至少有一家能售后的网点”。一种候选是 `SELECT city, MAX(has_service) AS serviced FROM scoped_outlets GROUP BY city`。因为标记只有 0 和 1，一组里存在 1，最大值就一定是 1。在标准查询清单里没有这个专用 action。

[测试中的 test_new_sql_and_correction](../tests/test_warehouse.py) 用可控的模型替身提交这条 SQL，验证它能通过校验并执行。该测试确认了代码能够接纳事先未定义的查询，实际模型的理解能力仍要用自己的网关另做评测。设置 `AGENT_MODE=qwen` 并配置 V5 独立模型参数后，依次检查规划器选择的路由、生成器收到的 `data`、模型的候选 SQL 和数据库返回值。不要把密钥或私有客户数据带入调试截图。

动态查询只允许在授权逻辑表上生成受控聚合。没有采集的字段、跨业务系统的关联和写操作均不在当前能力范围。离线规则只覆盖上面的组合、城市占比和同时具备销售与售后等示例，表达复杂时应切换在线分支并人工核对口径。

继续阅读 [17　授权和 SQL 校验](17_sql_guardrails.md)。
