"""对外提供知识、字段、范例和记忆检索。依赖 SQL 目录、分块器、向量索引及重排器，由 API 调用。"""
from collections import defaultdict
from pathlib import Path
from threading import RLock

from qdrant_client import models

from backend.text_to_sql.catalog import metadata

from .encoder import Encoder
from .index import Index, document, visible
from .rank import Reranker, rewrite

ROOT = Path(__file__).resolve().parents[2]
CITATION = ("source", "section", "text", "chunk_id", "doc_id", "kind", "digest", "offset")


def summary(item):
    """前端列表只需要文档身份、可见性和分块数量。"""
    return {"id": item["doc_id"], "name": item["source"], "kind": item["kind"],
                "shared": item["shared"], "owner": item["owner"], "chunks": item["chunks"]}


def builtins():
    """内置资料从受信目录加载，不向用户开放 SQL 目录写入接口。"""
    for path in sorted((ROOT / "knowledge").glob("*.md")):
        yield document(path.name, path.read_bytes(), "knowledge", None, None, True)
    for entry in metadata():
        kind = "sql" if entry["kind"] == "sql_example" else "schema"
        yield document(entry["title"], entry["text"], kind, None, None, True)


class Knowledge:
    """同步检索服务。FastAPI 使用工作线程调用，单进程内串行协调读写。"""

    def __init__(self, path=None):
        """创建持久或临时索引，同步本版资料并移除已下架的内置资料。"""
        self.lock = RLock()
        self.reranker = Reranker()
        self.index = Index(path, Encoder())
        try:
            self.sync_builtins()
        except Exception:
            self.close()
            raise

    def sync_builtins(self):
        """只管理内置域。更新内置文档时不会删除客户上传的内容。"""
        with self.lock:
            current = set()
            for parts in builtins():
                self.index.update(parts)
                current.add(parts[0]["doc_id"])
            field = models.FieldCondition(key="audience", match=models.MatchValue(value="builtin"))
            rows = self.index.scan(models.Filter(must=[field]))
            self.index.remove([d["chunk_id"] for d in rows if d["doc_id"] not in current])

    def put(self, filename, data, *, tenant, user, kind="knowledge", shared=False):
        """以同一用户的同名文档作为更新单元，个人记忆不允许共享。"""
        visible(kind, tenant, user)
        if kind not in {"knowledge", "sql", "schema", "memory"} or (shared and kind == "memory"):
            raise ValueError("不支持的文档用途或共享方式")
        if not filename.strip() or len(filename) > 240 or "/" in filename or "\\" in filename:
            raise ValueError("请使用不含目录的文件名")
        parts = document(filename, data, kind, tenant, user, shared)
        with self.lock:
            self.index.update(parts)
        return summary(parts[0])

    def list_docs(self, *, tenant, user, kind="knowledge"):
        """返回有权查看的自建文档清单，不展示系统内置资料。"""
        with self.lock:
            rows = self.index.scan(visible(kind, tenant, user))
            docs = {row["doc_id"]: summary(row) for row in rows if row["audience"] != "builtin"}
        return sorted(docs.values(), key=lambda d: d["name"])

    def _owned(self, tenant, user, kind):
        """从已过滤的候选中只选当前作者，防止共享文档的读者删除原件。"""
        grouped = defaultdict(list)
        for row in self.index.scan(visible(kind, tenant, user)):
            if row["audience"] != "builtin" and row["owner"] == str(user):
                grouped[row["doc_id"]].append(row["chunk_id"])
        return grouped

    def delete(self, doc_id, *, tenant, user, kind="knowledge"):
        """只删除当前身份拥有的文档，无法访问与不存在统一返回 False。"""
        with self.lock:
            ids = self._owned(tenant, user, kind).get(str(doc_id))
            self.index.remove(ids)
            return bool(ids)

    def delete_user(self, *, tenant, user, kind="memory"):
        """按用户和用途批量删除索引，返回删除的文档数。"""
        with self.lock:
            groups = self._owned(tenant, user, kind)
            self.index.remove([key for keys in groups.values() for key in keys])
            return len(groups)

    def search(self, question, *, tenant, user, kind="knowledge", k=3):
        """先过滤访问域再双路召回，只返回原文与引用信息，不让模型编造来源。"""
        condition = visible(kind, tenant, user)
        query = rewrite(question) if kind == "knowledge" else question
        if not query.strip() or k < 1:
            return []
        k = min(20, k)
        with self.lock:
            rows = {row["chunk_id"]: row for row in self.index.scan(condition)}
            if not rows:
                return []
            dense = self.index.dense(query, condition, max(12, k * 4))
            matches = self.reranker.rank(query, rows, dense, k, self.index.encoder.mode != "hash")
        return [dict(score=score, **{field: row[field] for field in CITATION}) for row, score in matches]

    def sql_context(self, question, tenant, user):
        """只检索授权的语义目录与经过验证的示例，客户上传内容不参与 SQL 指令形成。"""
        hits = []
        terms = question.replace("经销商", "网点").replace("门店", "网点")
        if "城市" in terms:
            terms += " 按城市统计 city"
        for kind, limit in (("schema", 5), ("sql", 2)):
            hits.extend(self.search(terms, tenant=tenant, user=user, kind=kind, k=limit))
        return "\n".join(f"[{h['kind']}] {h['section']} — {h['text']}" for h in hits)

    def close(self):
        """服务结束时释放 Qdrant 客户端或本地索引目录锁。"""
        self.index.client.close()
