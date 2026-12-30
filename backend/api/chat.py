"""SSE 入口。LangGraph 执行与网络输出分开，断开页面后可重新加载已提交的回答。"""

import asyncio
import json
import logging

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from langgraph.types import Command
from pydantic import BaseModel, Field

from backend.agent.graph import build
from backend.agent.runtime import Runtime
from backend.api.auth import DB, Auth
from backend.database.connection import owned, require
from backend.database.models import Conversation, Event, Run, now
from backend.memory.history import finish, resume, start

router = APIRouter()


class Question(BaseModel):
    """每次仅提交当前会话和问题。"""

    conversation_id: str
    message: str = Field(min_length=1, max_length=1500)


class Resume(BaseModel):
    """确认或拒绝计划。"""

    approved: bool


async def invoke(ctx, payload):
    """通过独立图线程实现跨服务重启的人工确认。"""
    config = {"configurable": {"thread_id": ctx.run_id}, "recursion_limit": 36}
    with ctx.tracer.start_as_current_span(
        "agent.run", record_exception=False, set_status_on_exception=False
    ) as span:
        span.set_attribute("run.id", ctx.run_id)
        state = await build(ctx).ainvoke(payload, config)
        span.set_attribute("route", state.get("route", "unknown"))
        for key, value in ctx.metrics.items():
            span.set_attribute(key, value)
    if pauses := state.get("__interrupt__"):
        state["reply"] = {"status": "approval", "answer": pauses[0].value}
    return state


async def supervise(ctx, payload):
    """定期检查跨进程取消信号，限制运行最长时间。"""
    task = asyncio.create_task(invoke(ctx, payload))
    try:
        async with asyncio.timeout(ctx.app.cfg.timeout):
            while not task.done():
                await asyncio.wait([task], timeout=0.45)
                with ctx.app.db() as db:
                    if db.get(Run, ctx.run_id).status == "cancelling":
                        raise asyncio.CancelledError()
            return await task
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


async def perform(ctx, payload):
    """写入完整结果后分块传输。错误响应不会泄露凭据与底层 SQL 异常。"""
    try:
        state = await supervise(ctx, payload)
    except asyncio.CancelledError:
        state = {"reply": {"status": "cancelled", "answer": "已取消任务。"}}
    except TimeoutError:
        state = {"reply": {"status": "error", "answer": "任务超时，请缩小查询范围。"}}
    except Exception as error:
        if ctx.app.cfg.testing:
            logging.exception("隔离测试中的任务失败")
        logging.warning("运行 %s 失败，异常类型 %s", ctx.run_id, type(error).__name__)
        state = {"reply": {"status": "error", "answer": "任务未完成，请检查输入或服务配置后重试。"}}
    try:
        item = finish(ctx, state)
        for pos in range(0, len(item["content"]), 24):
            ctx.queue.put_nowait({"type": "delta", "text": item["content"][pos : pos + 24]})
        ctx.queue.put_nowait({"type": "done", "message": item})
    except Exception as error:
        logging.warning("写入 %s 失败 %s", ctx.run_id, type(error).__name__)
        ctx.queue.put_nowait({"type": "error", "text": "结果保存失败，请稍后重试"})
    finally:
        ctx.queue.put_nowait(None)
        ctx.app.tasks.pop(ctx.run_id, None)


async def events(queue):
    """流式发送真实节点进度和已提交回答，空闲期间发送保活。"""
    while True:
        try:
            event = await asyncio.wait_for(queue.get(), 10)
        except TimeoutError:
            yield ": ping\n\n"
            continue
        if event is None:
            break
        yield "data: " + json.dumps(event, ensure_ascii=False, default=str) + "\n\n"


def stream(app, user, run, payload):
    """启动有时间边界的异步任务，避免服务端流缓存。"""
    queue = asyncio.Queue()
    queue.put_nowait({"type": "start", "run_id": run.id})
    ctx = Runtime(app, user, run.id, queue)
    app.tasks[run.id] = asyncio.create_task(perform(ctx, payload))
    return StreamingResponse(
        events(queue),
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"},
    )


@router.post("/chat")
async def chat(body: Question, request: Request, user=Auth):
    """开启普通查询或报告。"""
    app = request.app.state
    if not body.message.strip():
        raise HTTPException(422, "问题不能为空")
    if not await app.cache.allowed(user.tenant + user.id, 30):
        raise HTTPException(429, "本分钟提问次数过多")
    run, payload = start(app, user, body.conversation_id, body.message.strip())
    return stream(app, user, run, payload)


@router.post("/runs/{key}/resume")
async def approve(key: str, body: Resume, request: Request, user=Auth):
    """使用 Command 从暂停位置继续。"""
    app = request.app.state
    run = resume(app, user, key)
    return stream(app, user, run, Command(resume=body.approved))


@router.post("/runs/{key}/cancel")
def cancel(key: str, user=Auth, db=DB):
    """持久取消标记，避免仅关闭浏览器连接。"""
    run = require(db, Run, user, key)
    if run.status == "running":
        run.status = "cancelling"
    elif run.status == "approval":
        conv = require(db, Conversation, user, run.conversation_id)
        if conv.active_run == key:
            conv.active_run = None
        run.status = "cancelled"
    db.commit()
    return {"ok": True}


@router.get("/runs/{key}")
def detail(key: str, user=Auth, db=DB):
    """查询本轮指标。只有所有者能查看自己的 SQL 审计。"""
    run = require(db, Run, user, key)
    events = db.scalars(owned(Event, user).filter_by(run_id=key)) if user.role == "owner" else []
    return dict(
        status=run.status,
        metrics=run.metrics,
        expired=run.deadline < now(),
        tools=[dict(tool=e.tool, **e.detail) for e in events],
    )
