"""Qdrant 读写与访问边界。由 Knowledge 传入已认证租户及用户，所有查询在召回前过滤。"""
import hashlib
import json
import os
from uuid import NAMESPACE_URL, uuid5

from qdrant_client import QdrantClient, models

from .loader import chunks


def audience(tenant, user):
    """同一文档只属于一个可见域，结构化编码避免租户名与用户名拼接冲突。"""
    if tenant is None and user is None:
        return "builtin"
    return json.dumps([str(tenant), str(user) if user is not None else None], separators=(",", ":"))


def visible(kind, tenant, user):
    """用户可见内置规则、组织共享文档和自己的文档。记忆只能给本人。"""
    if tenant is None or user is None or not str(tenant).strip() or not str(user).strip():
        raise ValueError("缺少租户和用户标识")
    allowed = [audience(tenant, user)]
    if kind != "memory":
        allowed.extend([audience(tenant, None), "builtin"])
    return models.Filter(must=[
        models.FieldCondition(key="kind", match=models.MatchValue(value=kind)),
        models.FieldCondition(key="audience", match=models.MatchAny(any=allowed)),
    ])


def document_id(name, kind, tenant, user):
    """以所属域、用途和文件名计算稳定 ID，更新文档不会新增同名条目。"""
    return str(uuid5(NAMESPACE_URL, json.dumps([audience(tenant, user), kind, name])))


def document(name, data, kind, tenant, user, shared):
    """构造一份文档的片段和内容指纹，变更可见性同样触发载荷更新。"""
    identity = document_id(name, kind, tenant, user)
    raw = data.encode() if isinstance(data, str) else data
    digest = hashlib.sha256(raw).hexdigest()
    profile = {"doc_id": identity, "source": name, "kind": kind, "owner": str(user), "shared": shared,
                   "audience": audience(tenant, None if shared else user), "digest": digest}
    parts = chunks(name, data, kind)
    for i, part in enumerate(parts):
        part.update(profile, chunks=len(parts), chunk_id=str(uuid5(NAMESPACE_URL, f"{identity}/{i}")))
    return parts


class Index:
    """使用单集合保存不同用途的文档。集合按模型版本隔离，访问范围按 payload 过滤。"""

    def __init__(self, path, encoder):
        """显式 QDRANT_URL 指向服务模式，未设置时使用本地持久化或测试内存。"""
        self.encoder = encoder
        self.name = encoder.collection
        url = os.getenv("QDRANT_URL")
        if url:
            self.client = QdrantClient(url=url, api_key=os.getenv("QDRANT_API_KEY") or None, timeout=20)
        else:
            self.client = QdrantClient(path=str(path)) if path else QdrantClient(":memory:")
        if not self.client.collection_exists(self.name):
            size = len(encoder.encode(["网点"])[0])
            self.client.create_collection(
                self.name, vectors_config=models.VectorParams(size=size, distance=models.Distance.COSINE)
            )
        if url:
            self._ensure_fields()

    def _ensure_fields(self):
        """服务模式为权限过滤和单文档维护建立字段索引。"""
        fields = self.client.get_collection(self.name).payload_schema or {}
        for field in ("audience", "kind", "doc_id"):
            if field not in fields:
                self.client.create_payload_index(
                    self.name, field_name=field, field_schema=models.PayloadSchemaType.KEYWORD
                )

    def scan(self, condition):
        """只读取满足条件的片段及元数据。BM25 使用同一个权限过滤器。"""
        offset = None
        while True:
            rows, offset = self.client.scroll(
                self.name, scroll_filter=condition, offset=offset, limit=200, with_vectors=False
            )
            yield from (point.payload for point in rows)
            if offset is None:
                break

    def dense(self, question, condition, limit):
        """以同一编码器检索，返回片段 ID 与余弦相似度。"""
        vector = self.encoder.encode([question])[0]
        hits = self.client.query_points(
            self.name, query=vector, query_filter=condition, limit=limit, with_payload=False
        )
        return {str(item.id): float(item.score) for item in hits.points}

    def remove(self, ids):
        """按精确点 ID 删除文档的旧片段。"""
        if ids:
            self.client.delete(self.name, models.PointIdsList(points=list(ids)), wait=True)

    def update(self, parts):
        """未变更文档跳过向量化。先完成整份文档的编码，再替换并清理陈旧片段。"""
        sample = parts[0]
        match = models.MatchValue(value=sample["doc_id"])
        condition = models.Filter(must=[models.FieldCondition(key="doc_id", match=match)])
        old = list(self.scan(condition))
        keys = {part["chunk_id"] for part in parts}
        outdated = {item["chunk_id"] for item in old} - keys
        if not outdated and len(old) == len(parts) and all(
            row["digest"] == sample["digest"] and row["shared"] == sample["shared"] for row in old
        ):
            return
        vectors = []
        for i in range(0, len(parts), 16):
            texts = [p["section"] + " " + p["text"] for p in parts[i:i + 16]]
            vectors.extend(self.encoder.encode(texts))
        points = [models.PointStruct(id=p["chunk_id"], vector=v, payload=p)
                  for p, v in zip(parts, vectors, strict=True)]
        self.client.upsert(self.name, points, wait=True)
        self.remove(outdated)
