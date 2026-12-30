"""Dealer Atlas V5 ASGI 入口。由 Uvicorn 或测试调用，只装配 V5 的独立资源。"""

import asyncio
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select

from backend.api import auth, chat, history, reports
from backend.core.cache import Cache
from backend.core.config import ROOT, load
from backend.database.connection import factory
from backend.database.models import Document
from backend.llm.client import Client
from backend.memory.checkpoint import checkpoint
from backend.observability.tracing import provider
from backend.rag import Knowledge
from backend.warehouse import Warehouse


def setup(app, settings):
    """应用与测试使用不同数据目录。"""
    if settings is None:
        load_dotenv(ROOT / ".env")
    cfg = settings or load()
    cfg.home.mkdir(parents=True, exist_ok=True)
    app.cfg = cfg
    app.db = factory(cfg)
    app.wh = Warehouse(cfg.warehouse_url)
    app.rag = Knowledge(path=None if cfg.testing else cfg.home / "qdrant")
    app.model = Client(cfg)
    app.cache = Cache(cfg.redis_url)
    app.trace = provider(cfg)
    app.tasks = {}
    with app.db() as db:
        for doc in db.scalars(select(Document)):
            app.rag.put(doc.name, doc.content, tenant=doc.tenant, user=doc.user_id, kind=doc.kind)


async def guard(request: Request, call_next):
    """浏览器仅同源写入，登录接口独立限流。"""
    if request.method not in ("GET", "HEAD"):
        origin = request.headers.get("origin")
        if origin and urlsplit(origin).netloc != request.headers.get("host"):
            return JSONResponse({"detail": "来源不匹配"}, 403)
        if request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail": "请使用同源页面"}, 403)
        if int(request.headers.get("content-length", "0")) > 5 * 1024 * 1024:
            return JSONResponse({"detail": "请求过大"}, 413)
        if request.url.path.startswith("/api/auth/"):
            if not await request.app.state.cache.allowed(request.client.host, 20):
                return JSONResponse({"detail": "操作过于频繁"}, 429)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


def create_app(settings=None):
    """启动图检查点、数据与 API，退出时清理连接。"""

    @asynccontextmanager
    async def lifespan(server):
        """按服务生命周期管理模型与持久化资源。"""
        s = server.state
        setup(s, settings)
        async with checkpoint(s.cfg.checkpoint_url) as s.saver:
            try:
                yield
            finally:
                if s.tasks:
                    await asyncio.gather(*list(s.tasks.values()), return_exceptions=True)
                s.rag.close()
                s.wh.close()
                s.db.kw["bind"].dispose()
                s.trace.shutdown()
                if s.cache.redis:
                    await s.cache.redis.aclose()

    server = FastAPI(title="Dealer Atlas V5", lifespan=lifespan)
    server.middleware("http")(guard)
    for api in (auth, history, chat, reports):
        server.include_router(api.router, prefix="/api")
    dist = ROOT / "frontend" / "dist"
    if dist.is_dir():
        server.mount("/", StaticFiles(directory=dist, html=True))
    return server


app = create_app()
