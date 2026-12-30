"""生成可复现的 12 个月合成快照，供新建的 V5 实例、容器初始化和隔离测试使用。"""
import calendar
import os
from itertools import product

from sqlalchemy import create_engine, select
from sqlalchemy.engine import make_url

from backend.warehouse.models import VIEW, coverage, metadata, outlets, snapshots

CITIES = {
    "DE": ["柏林", "汉堡", "慕尼黑", "法兰克福", "科隆", "杜塞尔多夫"],
    "FR": ["巴黎", "里昂", "马赛", "波尔多", "尼斯", "图卢兹"],
    "ES": ["马德里", "巴塞罗那", "瓦伦西亚", "塞维利亚", "马拉加", "毕尔巴鄂"],
    "IT": ["罗马", "米兰", "都灵", "威尼斯", "佛罗伦萨", "那不勒斯", "博洛尼亚", "热那亚"],
}
BRANDS = ["BYD", "MG", "VW"]


def snapshot(month):
    """月序号从 1 开始，第一期为 2025 年 4 月。"""
    year, index = divmod(month + 2, 12)
    year, index = 2025 + year, index + 1
    day = calendar.monthrange(year, index)[1]
    return {"snapshot_id": month, "as_of": f"{year}-{index:02}-{day}", "source": "synthetic"}


def services(month, country, brand):
    """门店编号跨快照稳定。不同城市的增长、类型分布和品牌覆盖不同。"""
    b = BRANDS.index(brand)
    for i, city in enumerate(CITIES[country]):
        if i == 5 - b and b > 0:
            continue
        base = 2 + (i * 3 + b + list(CITIES).index(country)) % 8
        size = base + (month * (i % 3 + 1) + b) // 4
        for n in range(size):
            store_id = f"{country}-{brand}-{i:02}-{n:03}"
            info = {"snapshot_id": month, "country_code": country, "brand": brand, "city": city,
                        "outlet_id": store_id, "name": f"{city}{brand}合成网点{n+1}", "address": f"{city}示例街{n+1}号"}
            service = (n + b) % 10 < (3 if i % 2 == 0 else 7)
            if not service or n % 5 != 0:
                yield {**info, "outlet_type": "sales"}
            if service:
                yield {**info, "outlet_type": "service"}


def seed(engine):
    """建表建视图。已有快照时保留原数据，批量写入在同一事务内完成。"""
    metadata.create_all(engine)
    with engine.begin() as conn:
        if conn.execute(select(snapshots.c.snapshot_id).limit(1)).first():
            return
        create = "CREATE OR REPLACE SQL SECURITY INVOKER VIEW" if engine.dialect.name == "mysql" else "CREATE VIEW IF NOT EXISTS"
        conn.exec_driver_sql(f"{create} dealer_outlets_view AS {VIEW}")
        conn.execute(snapshots.insert(), [snapshot(i) for i in range(1, 13)])
        for month in range(1, 13):
            markets = [{"snapshot_id": month, "country_code": c, "brand": b} for c, b in product(CITIES, BRANDS)]
            conn.execute(coverage.insert(), markets)
            records = [item for c, b in product(CITIES, BRANDS) for item in services(month, c, b)]
            conn.execute(outlets.insert(), records)


def main():
    """容器初始化入口，仅允许目标为 V5 的专用 MySQL 库。"""
    uri = make_url(os.environ["WAREHOUSE_SEED_URL"])
    if uri.get_backend_name() != "mysql" or uri.database != "dealer_v5_data":
        raise SystemExit("只允许初始化专用 MySQL 库 dealer_v5_data。")
    engine = create_engine(uri)
    try:
        seed(engine)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
