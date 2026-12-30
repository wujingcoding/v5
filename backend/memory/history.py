"""短事务保存消息和运行状态。聊天 API 调用，检查点单独按运行 ID 保存。"""

from datetime import timedelta
from time import perf_counter

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from sqlalchemy import update

from backend.api.history import message
from backend.api.reports import markdown
from backend.database.connection import owner, require
from backend.database.models import Artifact, Conversation, Entry, Run, now, uid


def scope(user):
    """记录本轮数据访问边界，恢复时检查权限有没有变化。"""
    return {"tenant_id": user.tenant, "countries": user.markets, "brands": user.brands, "role": user.role}


def acquire(db, conv, user, run, seconds):
    """条件更新实现会话互斥，崩溃遗留的占用在到期后释放。"""
    old = conv.active_run
    if old:
        last = require(db, Run, user, old)
        if last.deadline > now():
            raise HTTPException(409, "当前对话正在运行或等待确认")
        last.status = "expired"
    check = update(Conversation).where(Conversation.id == conv.id, Conversation.active_run == old)
    result = db.execute(check.values(active_run=run.id, updated_at=now()))
    if result.rowcount != 1:
        raise HTTPException(409, "请等待上一轮请求结束")
    run.status = "running"
    run.deadline = now() + timedelta(seconds=seconds + 30)


def start(app, user, cid, question):
    """保存用户问题后立即提交，网络等待期间不占用应用数据库连接。"""
    with app.db.begin() as db:
        conv = require(db, Conversation, user, cid)
        run = Run(**owner(user), conversation_id=cid, id=uid(), question=question, scope=scope(user))
        acquire(db, conv, user, run, app.cfg.timeout)
        if conv.title == "新对话":
            conv.title = question[:38]
        db.add(run)
        db.add(Entry(**owner(user), role="user", conversation_id=cid, content=question))
        payload = dict(question=question, previous=conv.previous, summary=conv.summary, scope=run.scope)
    return run, payload


def resume(app, user, key):
    """只接受未过期且属于本人的一次审批。"""
    with app.db.begin() as db:
        run = require(db, Run, user, key)
        conv = require(db, Conversation, user, run.conversation_id)
        if run.scope != scope(user):
            raise HTTPException(403, "权限已变化，请重新发起分析")
        if conv.active_run != key or run.status != "approval" or run.deadline < now():
            raise HTTPException(409, "任务已过期或无需重复审批")
        claim = update(Run).where(Run.id == key, Run.status == "approval")
        if (
            db.execute(
                claim.values(status="running", deadline=now() + timedelta(seconds=app.cfg.timeout + 30))
            ).rowcount
            != 1
        ):
            raise HTTPException(409, "任务已恢复")
    return run


def persist_report(db, ctx, run, result):
    """在消息提交的同一事务保存报告。"""
    report = Artifact(
        id=uid(),
        **owner(ctx.user),
        title=run.question[:90],
        data=result["table"],
        text=markdown(result),
        conversation_id=run.conversation_id,
    )
    db.add(report)
    result["report_id"] = report.id


def update_conversation(conv, run, state, result):
    """简短摘要只存成功问答片段，避免把回忆历史的结果反复加进上下文。"""
    conv.updated_at = now()
    if run.status == "approval":
        run.deadline = now() + timedelta(hours=12)
    else:
        conv.active_run = None
    if "remember" in state and run.status in {"ok", "clarification"}:
        conv.previous = state["remember"]
    if run.status == "ok" and result["route"] != "memory":
        snippet = "\n问 " + run.question[:110] + " 答 " + result["answer"][:100]
        conv.summary = (conv.summary + snippet)[-900:]


def finish(ctx, state):
    """记住有效条件并原子提交最终结果、助手消息和运行统计。"""
    result = jsonable_encoder(state["reply"])
    result.update(
        route=state.get("route", "error"),
        steps=ctx.steps,
        run_id=ctx.run_id,
        elapsed_ms=round((perf_counter() - ctx.started) * 1000),
    )
    with ctx.app.db.begin() as db:
        run = require(db, Run, ctx.user, ctx.run_id)
        conv = require(db, Conversation, ctx.user, run.conversation_id)
        if conv.active_run != run.id:
            raise HTTPException(409, "任务已过期")
        if run.status == "cancelling":
            result.update(status="cancelled", answer="已取消任务。")
        run.status, run.metrics = result["status"], dict(ctx.metrics, elapsed_ms=result["elapsed_ms"])
        update_conversation(conv, run, state, result)
        if run.status == "ok" and result["route"] == "report":
            persist_report(db, ctx, run, result)
        item = Entry(
            **owner(ctx.user),
            conversation_id=conv.id,
            role="assistant",
            content=result["answer"],
            result=result,
        )
        db.add(item)
        db.flush()
        return message(item)
