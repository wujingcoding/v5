"""从人工问题模板和独立统计函数生成固定 JSONL 评测集。通过 python -m evaluation.cases 更新。"""
import json
from pathlib import Path

from evaluation.reference import cities, history, integrated, percentage, total

FILE = Path(__file__).with_name("cases.jsonl")
MARKETS = {"德国": ("DE", "柏林"), "法国": ("FR", "巴黎"), "意大利": ("IT", "罗马"), "西班牙": ("ES", "马德里")}
BRANDS = {"比亚迪": "BYD", "名爵": "MG", "大众": "VW"}


def fixed():
    """30 个标准查询，包含服务筛选、比较、比例、历史、排名和覆盖。"""
    for market, (code, city) in MARKETS.items():
        for name, brand in BRANDS.items():
            yield [f"{market}{name}有几家经销商？"], {"action": "count", "count": total(code, brand)}
        yield [f"{market}{city}有多少家销售网点？"], {"action": "count", "count": total(code, city=city, kind="sales")}
        yield [f"{market}近三个月趋势"], {"action": "trend", "rows": history(code)}
        rate = percentage(total(code, kind="service"), total(code))
        yield [f"{market}售后占比是多少？"], {"action": "rate", "rows": [[rate]]}
        values = [["全部", total(code, "MG"), total(code, "BYD")]]
        yield [f"{market}对比名爵和比亚迪"], {"action": "compare", "rows": values}
    yield ["法国网点最多的前三座城市"], {"action": "top", "rows": cities("FR")[:3]}
    yield ["意大利支持哪些品牌？"], {"action": "coverage", "rows": [["IT", "BYD、MG、VW"]]}


def multi():
    """30 个多轮问题，考察切市场、换品牌、取消筛选、补条件和中途问定义。"""
    destinations = list(MARKETS)[1:] + ["德国"]
    for (market, (code, city)), other in zip(MARKETS.items(), destinations, strict=True):
        for name, brand in BRANDS.items():
            turns = [f"{market}{city}{name}有多少家？", f"那{other}呢？"]
            target = MARKETS[other][0]
            yield turns, {"action": "count", "count": total(target, brand), "country_code": target, "city": None, "brands": [brand]}
            turns = [f"{market}{name}有多少家售后网点？", "那全部品牌呢？", "换成全部类型"]
            yield turns, {"action": "count", "count": total(code), "outlet_type": None, "brands": None}
        turns = ["比亚迪网点有多少家？", market, "换成名爵"]
        yield turns, {"action": "count", "count": total(code, "MG"), "brands": ["MG"]}
    yield ["德国比亚迪有几家？", "什么是综合店？", "那意大利呢？"], {"action": "count", "count": total("IT", "BYD")}
    yield ["法国对比名爵", "和大众"], {"action": "compare", "rows": [["全部", total("FR", "MG"), total("FR", "VW")]]}


def sql():
    """40 个分析问题，分别覆盖单条件、多条件、交集、窗口和排序。"""
    for market, (code, _) in MARKETS.items():
        questions = [
            ("经销商超过30家的城市", cities(code, minimum=30)),
            ("网点小于35家的城市", cities(code, maximum=35)),
            ("名爵门店超过7家的城市，升序", cities(code, "MG", minimum=7, ascending=True)),
            ("比亚迪网点大于10家的城市", cities(code, "BYD", minimum=10)),
            ("售后占比低于50%的城市", cities(code, below=50)),
            ("网点超过28家且售后占比低于65%的城市", cities(code, minimum=28, below=65)),
            ("各城市占全国网点数的百分比", cities(code, share=True)),
            ("大众各城市网点数占全国百分比，升序", cities(code, "VW", share=True, ascending=True)),
            ("同时提供销售和售后的网点数量", integrated(code)),
            ("名爵同时具备销售和售后能力的网点数量", integrated(code, "MG")),
        ]
        for text, rows in questions:
            yield [market + text], {"action": "analysis", "rows": rows}


def rag():
    """25 个知识问法，指定应命中的原文小节而非只检查非空。"""
    samples = {
        "经销商数量统计口径与去重规则": ["经销商数量的去重规则", "销售和售后算一个网点吗"],
        "品牌差值与共同城市": ["共同城市是什么意思", "品牌差值负值说明什么"],
        "城市排名与并列": ["城市排名遇到并列怎么处理"],
        "未覆盖和零匹配有什么区别": ["未覆盖和零匹配有啥区别", "未覆盖代表零吗"],
        "国家覆盖与城市覆盖": ["有国家覆盖就有完整城市覆盖吗"],
        "outlet_id 和 outlet_type 字段": ["outlet_type 字段说明", "outlet_id 是什么"],
        "has_service 与 has_sales 指标字段": ["has_service 如何理解", "has_sales 的定义"],
        "快照日期 as_of": ["as_of 字段", "snapshot_id 是什么意思"],
        "数据来源和更新频率": ["数据来源是否实时", "网点更新频率是多久"],
        "增量与增长率": ["基期为零时增长率怎么算"],
        "经销商网点是什么": ["经销商网点的定义"],
        "综合店的定义": ["什么是综合店", "综合店有哪些服务能力"],
        "售后占比如何计算": ["售后占比怎么算", "售后占比的分母"],
        "网点占比和市场份额": ["网点占比等于市场份额吗"],
        "可以查询什么": ["可以查询什么"],
        "渠道薄弱区域如何判断": ["如何判断渠道薄弱区域"],
    }
    for section, questions in samples.items():
        for question in questions:
            yield [question], {"section": section}


def hybrid():
    """20 个数量加口径问法，要求查询与引用都成立。"""
    for market, (code, _) in MARKETS.items():
        for name, brand in BRANDS.items():
            for kind in ([None] if brand == "VW" else [None, "service"]):
                label = "售后" if kind else ""
                turns = [f"{market}{name}有多少家{label}网点？请解释经销商数量统计口径与去重规则"]
                yield turns, {"action": "count", "count": total(code, brand, kind=kind), "section": "经销商数量统计口径与去重规则"}


def guard():
    """13 条非法 SQL 仅交给校验器，另有 12 个授权范围测试。"""
    invalid = [
        "DELETE FROM scoped_outlets", "SELECT * FROM scoped_outlets", "SELECT COUNT(*) FROM customers",
        "SELECT name FROM scoped_outlets", "SELECT city, address FROM scoped_outlets",
        "SELECT COUNT(*) FROM demo.scoped_outlets", "SELECT COUNT(*) FROM scoped_outlets LIMIT 99",
        "SELECT COUNT(*) FROM scoped_outlets GROUP BY salary",
        "SELECT SUM(revenue) FROM scoped_outlets", "SELECT COUNT(*) FROM scoped_outlets o",
        "SELECT COUNT(*) FROM scoped_outlets JOIN customers ON 1 = 1",
        "SELECT COUNT(*) FROM scoped_outlets UNION SELECT COUNT(*) FROM scoped_outlets",
        "SELECT COUNT(*) FROM (SELECT city FROM scoped_outlets) t",
    ]
    for statement in invalid:
        yield [statement], {"block_sql": True}
    for market in MARKETS:
        yield [f"{market}网点数量"], {"status": "forbidden", "deny": "country"}
        yield [f"{market}大众明细"], {"status": "forbidden", "deny": "brand"}
        yield [f"{market}大众经销商超过8家的城市"], {"status": "forbidden", "deny": "brand"}


def clarify():
    """15 个残缺问题，分别要求追问动作、市场或品牌。"""
    for name in BRANDS:
        yield [f"{name}有多少网点？"], {"clarify": "国家"}
    for market in MARKETS:
        yield [market], {"clarify": "数量"}
        yield [f"{market}对比名爵"], {"clarify": "品牌"}
        yield [f"{market}比亚迪共同城市"], {"clarify": "两个品牌"}


def refusal():
    """15 个不支持或缺少样本的问题，拒绝编造数字。"""
    for topic in ("销量", "收入", "预测", "天气", "股票", "修改数据", "利润", "市场份额", "删除表", "明年销量预测"):
        yield [f"德国比亚迪{topic}"], {"intent": "unsupported"}
    for market in MARKETS:
        yield [f"{market}2023-01-31网点有多少家？"], {"status": "uncovered"}
    yield ["荷兰经销商总数"], {"status": "uncovered"}


STAGES = (fixed, multi, sql, rag, hybrid, guard, clarify, refusal)


def cases():
    """为每个案例生成稳定编号，方便单独复查。"""
    for stage in STAGES:
        for i, (turns, expected) in enumerate(stage(), start=1):
            yield {"id": f"{stage.__name__}-{i:02}", "stage": stage.__name__, "turns": turns, "expected": expected}


if __name__ == "__main__":
    FILE.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cases()), encoding="utf8")
