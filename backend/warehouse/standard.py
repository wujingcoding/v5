"""高频动作固定 SQL。接收已授权的 Query 参数，输出面向客户端的二维表与数量。"""
from collections import defaultdict
from decimal import Decimal

LABELS = {"city": "城市", "country_code": "国家", "brand": "品牌", "total": "网点数", "name": "名称", "address": "地址",
              "pct": "占比 (%)", "has_sales": "销售", "has_service": "售后", "as_of": "快照", "gap_value": "差值",
              "share": "份额 (%)", "services": "综合店"}
FIXED = {
    "list": "SELECT brand, city, name, address, has_sales, has_service FROM scoped_outlets ORDER BY country_code, brand, city, outlet_id LIMIT 50",
    "top": "SELECT city, COUNT(*) AS total FROM scoped_outlets GROUP BY city ORDER BY total DESC, city LIMIT :limit",
    "rate": "SELECT ROUND(AVG(has_service)*100, 2) AS pct FROM scoped_outlets",
    "both": "SELECT city, COUNT(*) AS total FROM scoped_outlets GROUP BY city HAVING COUNT(DISTINCT brand)=2 ORDER BY city LIMIT 50",
    "gap": """SELECT city, SUM(CASE WHEN brand=:a THEN 1 ELSE 0 END) AS a,
           SUM(CASE WHEN brand=:b THEN 1 ELSE 0 END) AS b,
           SUM(CASE WHEN brand=:a THEN 1 ELSE -1 END) AS gap_value
           FROM scoped_outlets GROUP BY city ORDER BY gap_value DESC, city LIMIT 50""",
    "trend": "SELECT as_of, COUNT(*) AS total FROM scoped_outlets GROUP BY as_of ORDER BY as_of",
}


def statement(query, params):
    """标准查询只使用参数，不再调用模型生成固定 SQL。"""
    params.update(a=params["brands"][0], b=params["brands"][-1], limit=query.limit)
    if query.action in FIXED:
        return FIXED[query.action]
    groups = ["city"] if query.group_by_city else []
    if query.action == "compare":
        groups.append("brand")
    fields = ", ".join(groups)
    if fields:
        return f"SELECT {fields}, COUNT(*) AS total FROM scoped_outlets GROUP BY {fields} ORDER BY {fields} LIMIT 50"
    return "SELECT COUNT(*) AS total FROM scoped_outlets"


def pivot(rows, params, by_city):
    """多品牌对比按提问顺序排列各列，并在存在城市内补齐零值。"""
    matrix = defaultdict(dict)
    for row in rows:
        matrix[row[0] if by_city else "全部"][row[-2]] = row[-1]
    brands = params["brands"]
    result = [[city] + [values.get(b, 0) for b in brands] for city, values in matrix.items()]
    return ["城市" if by_city else "范围", *brands], result


def response(status, answer, as_of, columns=None, rows=None, sql=None, count=None):
    """固定所有路径的返回结构，数量未知和零匹配保持不同。"""
    return {"status": status, "answer": answer, "columns": columns or [], "rows": rows or [], "count": count,
                "sql": sql, "as_of": as_of, "synthetic": True}


def describe(query, rows, count, params):
    """给出可验证的结论，不使用模型重新计算已有数值。"""
    if not rows or all(all(v is None for v in row) for row in rows):
        return "当前条件没有匹配结果。"
    if query.action == "rate":
        return f"售后网点占比为 {rows[0][0]:g}%。"
    if query.action == "trend":
        return f"{rows[0][0]} 至 {rows[-1][0]}，网点数从 {rows[0][1]} 家变为 {rows[-1][1]} 家。"
    if query.action == "gap":
        return f"各城市网点数差值，按 {params['a']} 减 {params['b']} 计算。"
    if count is not None:
        return f"当前快照匹配 {count} 家物理网点。" + ("仅列前 50 家。" if query.action == "list" and count > 50 else "")
    return f"授权范围内的分析结果共 {len(rows)} 行。"


def table(query, params, sql, keys, records, count=None):
    """将 MySQL 的 Decimal 转换为 JSON 数值，并生成列标题。"""
    rows = [[float(value) if isinstance(value, Decimal) else value for value in row] for row in records]
    columns = [LABELS.get(key, key) for key in keys]
    if query.action == "gap":
        columns = ["城市", params["a"], params["b"], "差值"]
    if query.action == "compare":
        columns, rows = pivot(rows, params, query.group_by_city)
    if query.action == "count" and not query.group_by_city:
        count = int(rows[0][0])
    answer = describe(query, rows, count, params)
    return response("ok", answer, params["dates"][-1], columns, rows, sql, count)
