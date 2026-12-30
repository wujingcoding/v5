"""用 Python 集合独立计算金标准。只依赖合成记录生成器，不调用 SQL、检索器或规划器，由 cases 提前生成。"""
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from backend.warehouse.seed import BRANDS, services, snapshot


def stores(code, brand=None, month=12, kind=None, city=None):
    """合并一个网点的服务行，按城市分组，保留每个网点的服务集合。"""
    records = defaultdict(set)
    for b in ([brand] if brand else BRANDS):
        for row in services(month, code, b):
            key = row["city"], b, row["outlet_id"]
            records[key].add(row["outlet_type"])
    groups = defaultdict(list)
    for (name, _, _), capabilities in records.items():
        if city and name != city or kind and kind not in capabilities:
            continue
        groups[name].append(capabilities)
    return groups


def total(code, brand=None, **filters):
    """从合成网点集合直接数家数，允许零匹配。"""
    return sum(map(len, stores(code, brand, **filters).values()))


def percentage(numerator, denominator):
    """对百分数四舍五入到小数点后两位。"""
    value = Decimal(100 * numerator) / Decimal(denominator)
    return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def history(code):
    """取最后三个月的月末快照，逐月计算总量。"""
    return [[snapshot(m)["as_of"], total(code, month=m)] for m in (10, 11, 12)]


def cities(code, brand=None, *, minimum=0, maximum=None, below=None, share=False, ascending=False):
    """生成阈值筛选、售后比例和全国份额分析的期望二维表。"""
    groups = stores(code, brand)
    size = sum(map(len, groups.values()))
    rows = []
    for city, services_at_city in groups.items():
        n = len(services_at_city)
        if n <= minimum or (maximum and n >= maximum):
            continue
        values = [city, n]
        if below:
            service = sum("service" in caps for caps in services_at_city)
            if 100 * service >= below * n:
                continue
            values.append(percentage(service, n))
        if share:
            values.append(percentage(n, size))
        rows.append(values)
    return sorted(rows, key=lambda row: (row[1] if ascending else -row[1], row[0]))


def integrated(code, brand=None):
    """同时具有销售和售后能力的门店只计一次。"""
    return [[sum(len(caps) == 2 for entries in stores(code, brand).values() for caps in entries)]]
