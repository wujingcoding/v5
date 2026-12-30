"""为文档与查询构建同一向量空间。由检索服务选择离线、BGE 或 HTTPX 兼容接口。"""
import hashlib
import os
import re
from collections import Counter

import httpx


def tokens(text):
    """中文保留相邻字对，英文保留完整字段名与缩写，避免默认分词把整句当成一个词。"""
    terms = []
    for word in re.findall(r"[a-z0-9_]+|[\u4e00-\u9fff]+", text.lower()):
        if word.isascii() or len(word) == 1:
            terms.append(word)
        else:
            terms.extend(word[i:i + 2] for i in range(len(word) - 1))
    return terms


def hash_vector(text):
    """用稳定哈希分桶建立可复现的词面基线，只有 local/api 模式提供神经语义向量。"""
    vector = [0.0] * 2048
    for term, freq in Counter(tokens(text)).items():
        digest = hashlib.blake2b(term.encode(), digest_size=2).digest()
        vector[int.from_bytes(digest, "big") % len(vector)] += freq ** 0.5
    return vector


class Encoder:
    """按模型和地址区分索引，防止混用不同编码器生成的向量。"""

    def __init__(self):
        """仅显式选择 local 时加载权重，默认不调用外部服务。"""
        self.mode = os.getenv("EMBEDDING_MODE", "hash")
        self.url = os.getenv("EMBEDDING_URL", "").rstrip("/")
        self.name = os.getenv("EMBEDDING_MODEL") or "BAAI/bge-m3"
        if self.mode == "local":
            from sentence_transformers import SentenceTransformer

            self.model = SentenceTransformer(self.name)
        elif self.mode == "api" and not self.url:
            raise ValueError("EMBEDDING_URL 不能为空")
        elif self.mode not in {"hash", "api"}:
            raise ValueError("EMBEDDING_MODE 仅支持 hash、local 或 api")

    @property
    def collection(self):
        """语料增量更新不换集合，编码器变化才换集合。"""
        key = f"v5-rag-1|{self.mode}|{self.name}|{self.url}"
        return "dealer_" + hashlib.sha256(key.encode()).hexdigest()[:16]

    def encode(self, texts):
        """批量编码并按输入顺序返回向量，远程模式可使用内网兼容 API。"""
        if self.mode == "hash":
            return [hash_vector(text) for text in texts]
        if self.mode == "local":
            return self.model.encode(texts, normalize_embeddings=True).tolist()
        headers = {}
        if key := os.getenv("EMBEDDING_KEY"):
            headers["Authorization"] = f"Bearer {key}"
        response = httpx.post(self.url + "/embeddings", timeout=30, headers=headers,
                              json={"model": self.name, "input": texts})
        response.raise_for_status()
        items = sorted(response.json()["data"], key=lambda item: item["index"])
        if [item["index"] for item in items] != list(range(len(texts))):
            raise ValueError("Embedding 响应与输入数量不符")
        return [item["embedding"] for item in items]
