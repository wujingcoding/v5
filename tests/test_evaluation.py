"""离线案例完整性与结果回归。pytest 只使用内存合成样本及内置知识。"""
import asyncio
from collections import Counter

from evaluation.cases import cases
from evaluation.run import evaluate, load_cases


def test_labels():
    """检查题型分布、冻结文件、重复问题和重复编号。"""
    fixtures = load_cases()
    assert fixtures == list(cases())
    assert len({c["id"] for c in fixtures}) == 200
    assert len({tuple(c["turns"]) for c in fixtures}) == 200
    assert Counter(c["stage"] for c in fixtures) == {
        "fixed": 30, "multi": 30, "sql": 40, "rag": 25, "hybrid": 20, "guard": 25, "clarify": 15, "refusal": 15
    }


def test_regression():
    """逐条运行真实离线工具，故意改变一个期望值验证确实能发现偏差。"""
    fixtures = load_cases()
    wrong = dict(fixtures[0], expected={"count": -1})
    *reports, negative = asyncio.run(evaluate([*fixtures, wrong]))
    assert negative["error"].startswith("AssertionError count")
    assert not [r for r in reports if r["error"]]
