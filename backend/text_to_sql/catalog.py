"""为 RAG 和 SQL 生成器提供语义目录与示例。只使用授权视图定义，无需连接数据库。"""

FIELDS = {
    "country_code": "国家代码，德国 DE，法国 FR，意大利 IT，西班牙 ES",
    "brand": "网点所属品牌，BYD 比亚迪、MG 名爵、VW 大众",
    "city": "城市中文名，按城市统计用 GROUP BY city",
    "as_of": "月末的快照日期 YYYY-MM-DD。趋势要按 as_of 分组",
    "outlet_id": "品牌物理网点 ID。跨月份可重复，不能直接当作新增网点数",
    "has_service": "售后能力标记 0 或 1。维修和售后是同一概念",
    "has_sales": "销售能力标记 0 或 1。综合店同时有销售和售后",
}
METRICS = {
    "网点数": "COUNT(*)。同一月、市场和品牌下，一家物理门店只算一次。月度总量变化不等于新开店数。",
    "售后占比": "ROUND(AVG(has_service) * 100, 2)，分母含无售后的门店，不得先筛选 has_service。",
    "综合店数量": "SUM(has_sales * has_service)，销售和售后均为 1 才计入。",
    "城市占比": "城市网点数除以本次范围内全部城市网点数，空集合不返回占比。",
}
EXAMPLES = {
    "按城市统计网点数量": "SELECT city, COUNT(*) AS total FROM scoped_outlets GROUP BY city ORDER BY total DESC",
    "各品牌售后比例": "SELECT brand, ROUND(AVG(has_service)*100,2) AS pct FROM scoped_outlets GROUP BY brand",
    "各月综合店数量": "SELECT as_of, SUM(has_sales*has_service) AS total FROM scoped_outlets GROUP BY as_of",
}
SCHEMA = "仅能读取 scoped_outlets。它已按权限、日期、市场、品牌和城市筛选。每行是一个月的一个品牌物理网点。"


def metadata():
    """提供公共目录，避免把原始业务行或数据库凭据写入向量库。"""
    entries = [{"kind": "schema", "title": "scoped_outlets", "text": SCHEMA}]
    for kind, items in (("schema", FIELDS), ("metric", METRICS), ("sql_example", EXAMPLES)):
        entries.extend({"kind": kind, "title": name, "text": detail} for name, detail in items.items())
    return entries


def linked_context(question, months, retrieved):
    """单视图场景保留完整列白名单，额外选出与问题相关的指标和少量 SQL 范例。"""
    words = {question[i:i + 2] for i in range(len(question) - 1)}
    ranked = sorted(metadata()[1:], key=lambda d: sum(w in d["title"] + d["text"] for w in words), reverse=True)
    relevant = [x for x in ranked if x["kind"] == "metric"][:2]
    examples = [x for x in ranked if x["kind"] == "sql_example"][:2]
    return {"view": SCHEMA, "columns": FIELDS, "months": months, "metrics": relevant, "examples": examples,
                "retrieved": str(retrieved or "")[:2300]}
