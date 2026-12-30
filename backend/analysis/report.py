"""可恢复的多步报告。图节点每次处理一个市场品牌，按授权查询，输出可导出的结果表。"""

from langgraph.types import interrupt

from backend.analysis.deep import compute, narrative
from backend.warehouse import Query


def prepare(state):
    """固定工作量上限，明确比较的市场与品牌。"""
    plan, scope = state["plan"], state["scope"]
    countries = plan.get("countries") or (
        [plan["country_code"]] if plan.get("country_code") else scope["countries"]
    )
    brands = plan.get("brands") or scope["brands"]
    pairs = [[country, brand] for country in dict.fromkeys(countries) for brand in dict.fromkeys(brands)]
    if (
        not pairs
        or len(pairs) > 12
        or not set(countries) <= set(scope["countries"])
        or not set(brands) <= set(scope["brands"])
    ):
        return {"reply": {"answer": "请在授权范围内选择至多 12 个市场品牌组合。", "status": "unsupported"}}
    return {"pending": pairs, "facts": [], "skipped": []}


def approval(state):
    """暂停前无副作用，用户确认后从同一检查点继续。"""
    if state.get("reply"):
        return {}
    pairs = state["pending"]
    names = "、".join(f"{c}/{b}" for c, b in pairs)
    message = f"将分析 {names} 的网点总数及售后占比，最多执行 {2 * len(pairs)} 次只读查询。是否继续？"
    if not interrupt(message):
        return {"reply": {"status": "cancelled", "answer": "已取消报告，未执行分析查询。"}}
    return {}


async def investigate(ctx, state):
    """先取数量，存在网点时再计算占比。无数据的组合单独标识。"""
    (country, brand), *rest = state["pending"]
    args = dict(
        country_code=country, brands=[brand], as_of=state["plan"].get("as_of"), city=state["plan"].get("city")
    )
    total = await ctx.fixed(Query(action="count", **args))
    if total["status"] != "ok":
        return {"skipped": state["skipped"] + [country + "/" + brand], "pending": rest}
    pct = None
    if total["count"]:
        rate = await ctx.fixed(Query(action="rate", **args))
        if rate["status"] == "ok" and rate["rows"]:
            pct = rate["rows"][0][0]
    row = [country, brand, total["count"], pct]
    return {"facts": state["facts"] + [row], "pending": rest, "as_of": total["as_of"]}


async def summarize(ctx, state):
    """默认用确定性统计，可选调用 MCP 和 Deep Agents。"""
    rows = state["facts"]
    if not rows:
        return {"reply": {"status": "uncovered", "answer": "所选范围内没有可核验的快照。"}}
    counts = [r[2] for r in rows]
    total = sum(counts)
    if ctx.app.cfg.mcp:
        total = (await compute(counts))["total"]
    high = max(rows, key=lambda row: row[2])
    answer = f"截至 {state['as_of']}，{len(rows)} 个市场品牌组合共 {total} 个品牌物理网点。"
    answer += f"其中 {high[0]} 的 {high[1]} 有 {high[2]} 家，处于本次比较的最高值。"
    if state["skipped"]:
        answer += " 未纳入统计的组合有 " + "、".join(state["skipped"]) + "。"
    answer += " 各品牌分别去重，缺少目标城市和市场需求数据，不能仅凭网点数量判断市场潜力。"
    if ctx.app.cfg.deep and ctx.app.model.llm:
        answer += "\n\n模型补充观察\n" + await narrative(ctx.app.model.llm, rows, state["as_of"])
    table = dict(columns=["市场", "品牌", "网点数", "售后占比 (%)"], rows=rows)
    return {"reply": dict(status="ok", answer=answer, as_of=state["as_of"], table=table, chart="table")}
