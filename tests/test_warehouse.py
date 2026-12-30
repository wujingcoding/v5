"""仅在私有合成样本上验证标准查询、自主 SQL、权限和纠错；MySQL 集成测试显式开启。"""
import os

import pytest

from backend.text_to_sql.validator import UnsafeSQL, validate_sql
from backend.warehouse import Query, Scope, Warehouse

SCOPE = Scope(tenant_id="example", countries=["IT", "DE", "ES", "FR"], brands=["BYD", "MG", "VW"])
ITALY = Query(action="analysis", country_code="IT")


@pytest.fixture(scope="module", params=["sqlite"] + (["mysql"] if os.getenv("V5_TEST_MYSQL") == "1" else []))
def wh(request):
    """测试默认创建 SQLite 内存库，指定 MySQL 时仅接受 V5 的独立实例。"""
    if request.param == "mysql":
        from backend.warehouse.instance import connect, url
        connect("data").close()
        warehouse = Warehouse(url("data"))
    else:
        warehouse = Warehouse()
    yield warehouse
    warehouse.close()


def test_standard_queries(wh):
    """总数与分组之和相等，展示明细上限不能限制总数。"""
    def run(action, **kwargs):
        """将本用例的所有查询限定在意大利。"""
        return wh.run(Query(action=action, country_code="IT", **kwargs), SCOPE)

    counted = run("count")
    assert counted["count"] == 248
    assert sum(row[1] for row in run("count", group_by_city=True)["rows"]) == counted["count"]
    details = run("list")
    assert details["count"] == counted["count"] and len(details["rows"]) == 50
    assert len(run("top", limit=3)["rows"]) == 3
    assert run("compare", brands=["MG", "BYD"], group_by_city=True)["columns"] == ["城市", "MG", "BYD"]
    assert run("rate", outlet_type="service")["rows"] == run("rate")["rows"]
    assert len(run("both", brands=["BYD", "MG"])["rows"]) == 7
    assert run("gap", brands=["BYD", "MG"])["rows"][0][-1] > 0
    assert run("count", city="柏林")["count"] == 0


def test_timeline_and_scope(wh):
    """明确月份，不在样本时间范围的查询返回未知。"""
    assert wh.as_of == "2026-03-31"
    result = wh.run(Query(action="trend", country_code="IT", months=3), SCOPE)
    assert [item[0] for item in result["rows"]] == ["2026-01-31", "2026-02-28", "2026-03-31"]
    assert result["rows"][0][1] < result["rows"][-1][1]
    assert wh.run(Query(action="count", as_of="2024-12-31", country_code="IT"), SCOPE)["status"] == "uncovered"
    restricted = Scope(tenant_id="acme", countries=["DE"], brands=["BYD"])
    assert wh.run(Query(action="coverage"), restricted)["rows"] == [["DE", "BYD"]]
    assert wh.run(Query(action="coverage", country_code="FR"), restricted)["status"] == "forbidden"
    assert wh.run(Query(action="count", country_code="DE", brands=["MG"]), restricted)["status"] == "forbidden"
    assert wh.run(Query(action="gap", country_code="DE"), restricted)["status"] == "clarification"


@pytest.mark.asyncio
async def test_composable_demo(wh):
    """验证多个阈值与两个方言下的百分比计算，避免只检查 SQL 是否可执行。"""
    results = await wh.analyze("意大利经销商数量超过5家且售后占比低于50%的城市", ITALY, SCOPE)
    assert results["rows"] == [["都灵", 39, 35.9], ["博洛尼亚", 33, 33.33], ["罗马", 27, 29.63], ["佛罗伦萨", 24, 33.33]]
    narrow = await wh.analyze("意大利网点数量超过30家且售后占比低于35%的城市", ITALY, SCOPE)
    assert narrow["rows"] == [["博洛尼亚", 33, 33.33]]
    share = await wh.analyze("各城市网点数量占全国的百分比", ITALY, SCOPE)
    assert sum(row[2] for row in share["rows"]) == pytest.approx(100, abs=.05)
    assert (await wh.analyze("同时有销售和售后的网点数", ITALY, SCOPE))["rows"][0][0] > 0
    months = ITALY.model_copy(update={"months": 3})
    monthly = await wh.analyze("近3个月各城市网点数占全国百分比", months, SCOPE)
    for date in wh.dates[-3:]:
        shares = [row[-1] for row in monthly["rows"] if row[0] == date]
        assert sum(shares) == pytest.approx(100, abs=.05)


@pytest.mark.asyncio
async def test_new_sql_and_correction(wh):
    """未提前定义的查询可通过，第一轮使用未知字段时只反馈受控错误。"""
    attempts = []

    async def ask(prompt, data, schema, name):
        """模拟独立于业务实现的两次网关响应。"""
        assert name == "submit_sql"
        assert data["retrieved"] == "取最高值"
        attempts.append(data)
        if len(attempts) == 1:
            return schema(sql="SELECT SUM(unknown) AS s FROM scoped_outlets")
        assert "hint" in data["correction"]
        return schema(sql="SELECT city, MAX(has_service) AS serviced FROM scoped_outlets GROUP BY city ORDER BY city")

    result = await wh.analyze("按城市判断有无售后", ITALY, SCOPE, ask=ask, context="取最高值")
    assert result["attempts"] == 2
    assert len(result["rows"]) == 8 and all(item[1] == 1 for item in result["rows"])


@pytest.mark.asyncio
async def test_scope_applies_before_model(wh):
    """越权请求直接返回，不发送元数据给模型。"""
    scope = Scope(tenant_id="demo", countries=["FR"], brands=["MG"])

    async def must_not_run(*args):
        """不应到达此调用。"""
        pytest.fail("越权请求不应发送给模型")

    assert (await wh.analyze("意大利", ITALY, scope, ask=must_not_run))["status"] == "forbidden"


@pytest.mark.asyncio
async def test_bounded_retries(wh):
    """无法修复的只读候选最多提交三次，拒绝时不返回虚构行。"""
    async def ask(prompt, data, schema, name):
        """稳定复现缺失分组的错误。"""
        return schema(sql="SELECT city, COUNT(*) FROM scoped_outlets")

    result = await wh.analyze("逐个城市统计", ITALY, SCOPE, ask=ask)
    assert result["attempts"] == 3
    assert result["status"] == "unsupported" and result["rows"] == []


@pytest.mark.parametrize("sql", [
    "SELECT COUNT(*) FROM unauthorized",
    "SELECT COUNT(*) FROM example.scoped_outlets",
    "SELECT name FROM scoped_outlets",
    "SELECT SUM(unknown) FROM scoped_outlets",
    "SELECT SUM(unknown) AS unknown FROM scoped_outlets",
    "SELECT city, COUNT(*) FROM scoped_outlets",
    "SELECT outlet_id, COUNT(*) FROM scoped_outlets GROUP BY outlet_id",
    "SELECT * FROM scoped_outlets",
    "SELECT COUNT(*) FROM scoped_outlets LIMIT 500",
    "SELECT COUNT(*) FROM scoped_outlets; SELECT 1",
    "SELECT COUNT(*) FROM scoped_outlets JOIN extra ON 1=1",
    "SELECT unapproved_fn(COUNT(*)) FROM scoped_outlets",
    "SELECT COUNT(*) FROM scoped_outlets WHERE city IN (SELECT city FROM scoped_outlets)",
    "SELECT COUNT(*) FROM scoped_outlets FOR UPDATE",
    "UPDATE scoped_outlets SET city = 'x'",
])
def test_policy(sql):
    """拒绝非白名单语句和组合。"""
    with pytest.raises(UnsafeSQL):
        validate_sql(sql)
