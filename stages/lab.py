"""八个学习实验共享的浏览器替身。真实调用 FastAPI 与 LangGraph，仅在临时目录使用合成数据。"""

import json
import os
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from backend.core.config import Settings
from backend.main import create_app

ACCOUNT = {"name": "学习者", "email": "lab@example.com", "password": "lab-only-password"}


def show_stream(response):
    """展示浏览器收到的事件，在调试器里可逐个检查。"""
    response.raise_for_status()
    for line in response.text.splitlines():
        if not line.startswith("data: "):
            continue
        event = json.loads(line[6:])
        if event["type"] == "step":
            print("  →", event["text"])
        if event["type"] == "done":
            item = event["message"]
            print(item["result"]["status"], item["content"])
            return item
    raise RuntimeError("没有收到最终消息")


def ask(client, cid, question):
    """发送和真实网页一样的 JSON 问题。"""
    print("\n提问", question)
    item = show_stream(client.post("/api/chat", json={"conversation_id": cid, "message": question}))
    if item["result"]["status"] == "error":
        raise RuntimeError(item["content"])
    return item


def demo(number):
    """每节课使用新的学习账号和独立文件，禁用外部模型和向量地址。"""
    for key in ("QDRANT_URL", "RERANK_MODEL", "EMBEDDING_MODE", "QDRANT_API_KEY"):
        os.environ.pop(key, None)
    lesson = import_module("stages.v" + number.replace(".", "_"))
    with TemporaryDirectory() as home:
        settings = Settings(home=Path(home), testing=True)
        with TestClient(create_app(settings)) as client:
            client.post("/api/auth/register", json=ACCOUNT).raise_for_status()
            cid = client.post("/api/conversations", json={}).json()["id"]
            lesson.run(client, cid)
