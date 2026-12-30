"""会话、消息、反馈与私有资料管理。依赖 ORM、Qdrant 及认证接口。"""

from typing import Literal

from fastapi import APIRouter, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from backend.api.auth import DB, Auth
from backend.database.connection import owned, owner, require
from backend.database.models import Artifact, Conversation, Document, Entry, Event, Feedback, Run, now, uid

router = APIRouter()


class Title(BaseModel):
    """会话显示名称。"""

    title: str = Field(default="新对话", min_length=1, max_length=100)


class Review(BaseModel):
    """只接受正负评价。"""

    rating: Literal[1, -1]
    comment: str = Field(default="", max_length=500)


class Memory(BaseModel):
    """由用户确认写入的语义记忆。"""

    text: str = Field(min_length=1, max_length=800)


def brief(obj):
    """向用户展示会话标识和更新时间。"""
    return dict(
        id=obj.id, title=obj.title, updated_at=obj.updated_at.isoformat() + "Z", active_run=obj.active_run
    )


def message(entry):
    """把持久消息转成 SSE 与历史记录共用的结构。"""
    return dict(
        id=entry.id,
        role=entry.role,
        content=entry.content,
        result=entry.result,
        created_at=entry.created_at.isoformat() + "Z",
    )


@router.get("/conversations")
def history(search: str = "", user=Auth, db=DB):
    """按标题或完整聊天内容搜索当前用户自己的会话。"""
    q = owned(Conversation, user)
    if search:
        term = search[:100]
        hits = (
            select(Entry.conversation_id)
            .filter_by(**owner(user))
            .where(Entry.content.contains(term, autoescape=True))
        )
        q = q.where(Conversation.title.contains(term, autoescape=True) | Conversation.id.in_(hits))
    return [brief(c) for c in db.scalars(q.order_by(Conversation.updated_at.desc()))]


@router.post("/conversations")
def create(body: Title = Title(), user=Auth, db=DB):
    """创建空会话。"""
    conv = Conversation(**owner(user), title=body.title)
    db.add(conv)
    db.commit()
    return brief(conv)


@router.patch("/conversations/{cid}")
def rename(cid: str, body: Title, user=Auth, db=DB):
    """重命名本人会话。"""
    conv = require(db, Conversation, user, cid)
    conv.title = body.title
    db.commit()
    return brief(conv)


@router.get("/conversations/{cid}/messages")
def messages(cid: str, user=Auth, db=DB):
    """按创建时间重新加载聊天内容。"""
    require(db, Conversation, user, cid)
    q = (
        owned(Entry, user)
        .filter_by(conversation_id=cid)
        .order_by(Entry.created_at, Entry.role.desc(), Entry.id)
    )
    return [message(entry) for entry in db.scalars(q)]


@router.delete("/conversations/{cid}")
async def remove(cid: str, request: Request, user=Auth, db=DB):
    """先清理图线程，再按归属清理派生结果和反馈。"""
    conv = require(db, Conversation, user, cid)
    if conv.active_run and require(db, Run, user, conv.active_run).deadline > now():
        raise HTTPException(409, "请等待当前任务结束或先取消")
    runs = db.scalars(owned(Run, user).filter_by(conversation_id=cid)).all()
    for run in runs:
        await request.app.state.saver.adelete_thread(run.id)
    db.execute(delete(Event).where(Event.run_id.in_([run.id for run in runs])))
    ids = select(Entry.id).where(Entry.conversation_id == cid)
    db.execute(delete(Feedback).where(Feedback.message_id.in_(ids)))
    for table in (Entry, Run, Artifact):
        db.execute(delete(table).where(table.conversation_id == cid))
    db.delete(conv)
    db.commit()
    return {"ok": True}


@router.post("/messages/{mid}/feedback")
def feedback(mid: str, body: Review, user=Auth, db=DB):
    """保存或更新反馈，未经验证的内容不进入共享案例库。"""
    require(db, Entry, user, mid)
    review = db.scalar(owned(Feedback, user).filter_by(message_id=mid)) or Feedback(
        **owner(user), message_id=mid
    )
    review.rating, review.comment = body.rating, body.comment
    db.add(review)
    db.commit()
    return {"ok": True}


def describe(doc):
    """文件不返回原始二进制，记忆返回原文。"""
    if doc.kind == "memory":
        return dict(id=doc.id, text=doc.content.decode())
    return dict(id=doc.id, name=doc.name, chunks=doc.chunks, created_at=doc.created_at.isoformat() + "Z")


@router.get("/documents")
def documents(user=Auth, db=DB):
    """列出个人上传的资料。"""
    return [describe(doc) for doc in db.scalars(owned(Document, user).filter_by(kind="knowledge"))]


@router.get("/memories")
def memories(user=Auth, db=DB):
    """查看个人显式记忆。"""
    return [describe(doc) for doc in db.scalars(owned(Document, user).filter_by(kind="memory"))]


def index_document(app, db, user, kind, name, data):
    """向量索引与原文用稳定文件名关联，同名更新。"""
    if user.role == "viewer":
        raise HTTPException(403, "只读用户不可写入资料")
    if not name or len(name) > 180 or len(data) > 4194304 or not data.strip():
        raise HTTPException(422, "文件为空、过大或名称过长")
    try:
        obj = app.rag.put(name, data, tenant=user.tenant, user=user.id, kind=kind)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    doc = db.scalar(owned(Document, user).filter_by(kind=kind, name=name)) or Document(
        **owner(user), kind=kind, name=name
    )
    doc.content, doc.index_id, doc.chunks = data, obj["id"], obj["chunks"]
    db.add(doc)
    db.commit()
    return describe(doc)


@router.post("/documents")
def upload(request: Request, file: UploadFile, user=Auth, db=DB):
    """解析私有知识文件。"""
    name = (file.filename or "").replace(chr(92), "/").split("/")[-1]
    return index_document(request.app.state, db, user, "knowledge", name, file.file.read(4194305))


@router.post("/memories")
def remember(body: Memory, request: Request, user=Auth, db=DB):
    """保存用户明示的个人经验。"""
    return index_document(request.app.state, db, user, "memory", uid() + ".txt", body.text.encode())


@router.delete("/memories/{key}")
@router.delete("/documents/{key}")
def forget(key: str, request: Request, user=Auth, db=DB):
    """同时清理原文和个人向量。"""
    doc = require(db, Document, user, key)
    request.app.state.rag.delete(doc.index_id, tenant=user.tenant, user=user.id, kind=doc.kind)
    db.delete(doc)
    db.commit()
    return {"ok": True}
