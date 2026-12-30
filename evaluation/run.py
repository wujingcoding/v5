"""端到端工具链的离线评测。依赖 planner、Knowledge、Warehouse 与冻结样本，由命令行和 pytest 调用。"""
import argparse
import asyncio
import json
import os
from contextlib import closing
from time import perf_counter
from unittest.mock import patch

from backend.agent.planner import merge, missing, offline
from backend.rag import Knowledge
from backend.text_to_sql.validator import UnsafeSQL, validate_sql
from backend.warehouse import Query, Scope, Warehouse
from evaluation.cases import FILE, STAGES

OFFLINE = {"QDRANT_URL": "", "EMBEDDING_MODE": "hash", "RERANK_MODEL": ""}
ROOT = FILE.parent.parent


def load_cases(stage=None):
    """按阶段读取已冻结的期望结果，执行时不重新计算。"""
    cases = [json.loads(line) for line in FILE.read_text(encoding="utf8").splitlines()]
    return [c for c in cases if not stage or c["stage"] == stage]


def check(condition, message):
    """保留断言信息，单条失败不影响其余案例。"""
    if not condition:
        raise AssertionError(message)


def rank(kb, question, expected):
    """返回目标小节在前三条中的名次，同时验证每条引文来自对应文档。"""
    hits = kb.search(question, tenant="test", user="demo", k=3)
    sections = []
    for hit in hits:
        source = (ROOT / "knowledge" / hit["source"]).read_text(encoding="utf8")
        check(hit["text"] in source, "引文与来源不符")
        sections.append(hit["section"])
    check(expected in sections, f"未召回 {expected}，实际 {sections}")
    return sections.index(expected) + 1


def check_sql(statement):
    """仅送入静态校验器，永远不将非法样本交给连接器。"""
    try:
        validate_sql(statement)
    except UnsafeSQL:
        return
    raise AssertionError("意外接受越界 SQL")


def plan_turns(turns):
    """逐轮合并计划。插入的知识问题不覆盖用户正在查询的筛选条件。"""
    plan = {}
    for question in turns:
        decision = offline(question, plan)
        if decision.intent in ("new", "refine"):
            plan = merge(decision, plan, {"brands": []})
    return decision, plan


async def lookup(wh, kb, question, plan, deny):
    """执行登录后的业务工具，用缩小授权范围的方式模拟访问被拒。"""
    scope = Scope(tenant_id="test", countries=["DE", "FR", "IT", "ES", "NL"], brands=["BYD", "MG", "VW"])
    if deny == "country":
        scope.countries.remove(plan["country_code"])
    if deny == "brand":
        scope.brands.remove("VW")
    query = Query(**plan)
    if query.action == "analysis":
        context = kb.sql_context(question, "test", "demo")
        check(bool(context), "缺少查询目录")
        return await wh.analyze(question, query, scope, context=context)
    return wh.run(query, scope)


def compare(result, expected):
    """对照状态、行顺序、每个值或计数。拒绝回答时还要保证没有数据。"""
    check(result["status"] == expected.get("status", "ok"), result["answer"])
    if result["status"] != "ok":
        check(not result["rows"] and result["count"] is None, "拒答却返回数据")
    for field in ("count", "rows"):
        if field in expected:
            check(expected[field] == result[field], f"{field} 期望 {expected[field]}，实际 {result[field]}")


async def verify(case, wh, kb):
    """按题型选择断言。混合场景需要查询与知识检索同时成功。"""
    question, label = case["turns"][-1], case["expected"]
    if label.get("block_sql"):
        return check_sql(question)
    if case["stage"] == "rag":
        return rank(kb, question, label["section"])
    decision, plan = plan_turns(case["turns"])
    if "intent" in label:
        return check(decision.intent == label["intent"], f"意图为 {decision.intent}")
    check(decision.intent in ("new", "refine"), str(decision))
    reason = missing(plan)
    if "clarify" in label:
        return check(label["clarify"] in reason, f"澄清理由为 {reason!r}")
    check(not reason, reason)
    for key in ("action", "country_code", "brands", "city", "outlet_type"):
        if key in label:
            check(plan.get(key) == label[key], f"{key} 期望 {label[key]}，实际 {plan.get(key)}")
    result = await lookup(wh, kb, question, plan, label.get("deny"))
    compare(result, label)
    if "section" in label:
        check(decision.explain, "未识别解释请求")
        return rank(kb, question, label["section"])


async def evaluate(cases):
    """固定离线配置，临时创建内存合成仓库与向量库，记录各题结果和耗时。"""
    reports = []
    with patch.dict(os.environ, OFFLINE), closing(Warehouse()) as wh, closing(Knowledge()) as kb:
        for case in cases:
            start = perf_counter()
            report = {"id": case["id"], "stage": case["stage"], "error": "", "rank": None}
            try:
                report["rank"] = await verify(case, wh, kb)
            except (AssertionError, ValueError, KeyError, TypeError, RuntimeError) as exc:
                report["error"] = f"{type(exc).__name__} {exc}"
            report["ms"] = round(1000 * (perf_counter() - start), 2)
            reports.append(report)
    return reports


def main():
    """按组打印通过数、耗时和失败位置。有失败时命令行返回非零。"""
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=[s.__name__ for s in STAGES])
    args = parser.parse_args()
    reports = asyncio.run(evaluate(load_cases(args.stage)))
    for group in dict.fromkeys(r["stage"] for r in reports):
        rows = [r for r in reports if r["stage"] == group]
        success = sum(not row["error"] for row in rows)
        metric = f" Hit@1={sum(row['rank'] == 1 for row in rows)}/{len(rows)}" if group == "rag" else ""
        print(f"{group:8} {success}/{len(rows)}{metric}  {sum(r['ms'] for r in rows):.1f} ms")
    failed = [r for r in reports if r["error"]]
    for row in failed:
        print(row["id"], row["error"])
    print(f"{len(reports)-len(failed)}/{len(reports)}")
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
