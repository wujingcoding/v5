"""BM25 与向量召回后按排名融合，支持本地 CrossEncoder 重排，由 Knowledge.search 调用。"""
import math
import os
import re
from collections import Counter, defaultdict

from .encoder import tokens


def rewrite(question):
    """从混合问题中聚焦业务解释子句，保留原问题的指标关键词。"""
    parts = re.split(r"[，,。？?]|并解释|并说明", question.strip(" ，,。？?"))
    clause = parts[-1].strip() if parts else question
    count = re.search(r"怎么统计|统计口径|去重|重复|算几家|算一家", clause)
    if count and not re.search("比例|占比", question):
        return f"{clause} 经销商数量统计口径 物理网点去重"
    if re.search(r"占比|比例", question) and re.search(r"售后|维修", question):
        return f"{question} 售后占比如何计算"
    return question


def bm25(query_terms, documents):
    """在当前可见语料上计算 BM25，使用 k1=1.2、b=0.75 避免长文档天然占优。"""
    counts = {key: Counter(tokens(row["section"] + " " + row["text"])) for key, row in documents.items()}
    n = len(counts)
    avg = sum(freq.total() for freq in counts.values()) / max(1, n) or 1
    scores = defaultdict(float)
    for term in sorted(query_terms):
        df = sum(term in freq for freq in counts.values())
        if not df:
            continue
        idf = math.log(1 + (n - df + .5) / (df + .5))
        for key, freq in counts.items():
            if term in freq:
                weight = 1.2 * (.25 + .75 * freq.total() / avg)
                scores[key] += idf * (freq[term] * 2.2) / (freq[term] + weight)
    return scores


def rrf(rankings, size):
    """分别排序取候选，再按名次倒数累加，避免直接相加两种不同量纲的分数。"""
    fused = defaultdict(float)
    for scores in rankings:
        order = sorted(scores, key=lambda key: (-scores[key], key))
        for position, key in enumerate(order[:size], start=1):
            if scores[key] > 0:
                fused[key] += 1 / (60 + position)
    return fused


class Reranker:
    """从小批候选中重排，默认词面与标题加权，可配置本地交叉编码器。"""

    def __init__(self):
        """可选模型只在初始化时加载一次。"""
        self.model = None
        if name := os.getenv("RERANK_MODEL"):
            from sentence_transformers import CrossEncoder

            self.model = CrossEncoder(name)

    def rank(self, question, records, dense, k, semantic):
        """稠密和词面候选取并集，按检索方式排除零证据，再计算最终排序。"""
        terms = set(tokens(question))
        lexical = bm25(terms, records)
        fused = rrf([dense, lexical], max(12, 4 * k))
        scores = {}
        for key, rrf_score in fused.items():
            if key not in records:
                continue
            title, text = records[key]["section"], records[key]["text"]
            common = terms.intersection(tokens(title + " " + text))
            overlap = len(common) / max(1, len(terms))
            if not common and not (semantic and dense.get(key, 0) >= .42):
                continue
            if overlap < .13 and dense.get(key, 0) < .18 and max(map(len, common), default=0) < 3:
                continue
            title_match = len(terms.intersection(tokens(title))) / max(1, len(terms))
            field_match = any("_" in term for term in common)
            scores[key] = (10 * rrf_score + .35 * overlap + .25 * title_match
                           + .25 * dense.get(key, 0) + .4 * field_match)
        ordered = sorted(scores, key=lambda key: (-scores[key], key))[:max(12, k)]
        if self.model and ordered:
            pairs = [(question, records[key]["section"] + "\n" + records[key]["text"]) for key in ordered]
            scores = dict(zip(ordered, map(float, self.model.predict(pairs)), strict=True))
            ordered.sort(key=scores.get, reverse=True)
        return [(records[key], round(scores[key], 5)) for key in ordered[:k]]
