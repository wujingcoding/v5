"""端到端功能。测试客户端贯穿 API、真实 LangGraph、隔离向量库及临时合成仓库。"""

import json
import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.core.config import Settings
from backend.main import create_app

ACCOUNT = dict(email="learner@example.com", password="learn-atlas-v5")


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    """每个测试只生成自己的合成数据，禁用远端检索服务。"""
    for key in ["QDRANT_URL", "RERANK_MODEL", "EMBEDDING_MODE", "QDRANT_API_KEY"]:
        monkeypatch.delenv(key, raising=False)
    if os.getenv("TEST_NEW_V5_MYSQL") == "1":
        from backend.warehouse.instance import connect, url

        connect("data").close()
        monkeypatch.setitem(ACCOUNT, "email", f"test-{uuid4().hex}@example.com")
        return Settings(tmp_path, url("app"), url("data"), url("checkpoint"), testing=True)
    return Settings(home=tmp_path, testing=True)


def enter(app, register=True):
    """建立当前用户会话。"""
    path = "register" if register else "login"
    response = app.post("/api/auth/" + path, json=ACCOUNT | {"name": "新同学"})
    assert response.status_code == 200, response.text
    return response.json()


def create(app):
    """新话题仅持有标识。"""
    return app.post("/api/conversations", json={}).json()["id"]


def event_result(resp):
    """从标准 SSE 事件中提取最终记录。"""
    assert resp.status_code == 200, resp.text
    events = [json.loads(s[6:]) for s in resp.text.splitlines() if s.startswith("data: ")]
    assert events[0]["type"] == "start" and events[-1]["type"] == "done", events
    item = events[-1]["message"]
    assert "".join(e["text"] for e in events if e["type"] == "delta") == item["content"]
    assert item["result"]["status"] != "error", item
    return item


def ask(app, cid, text):
    """模拟一次浏览器提问。"""
    return event_result(app.post("/api/chat", json=dict(conversation_id=cid, message=text)))


def test_identity(cfg):
    """5.0 注册、Cookie、同源校验和跨组织隔离。"""
    with TestClient(create_app(cfg)) as app:
        assert app.get("/api/me").status_code == 401
        user = enter(app)
        assert user["role"] == "owner"
        denied = app.post("/api/conversations", json={}, headers={"origin": "http://another.example"})
        assert denied.status_code == 403
        cid = create(app)
        app.post("/api/auth/logout")
        assert app.get("/api/conversations").status_code == 401
        other = app.post(
            "/api/auth/register", json=ACCOUNT | dict(name="另一位", email="o-" + ACCOUNT["email"])
        ).json()
        assert user["tenant"] != other["tenant"]
        assert app.get(f"/api/conversations/{cid}/messages").status_code == 404
        assert app.delete(f"/api/conversations/{cid}").status_code == 404


def test_persist(cfg):
    """5.1 重建服务再登录，历史、条件、偏好和个人长期记忆仍然可用。"""
    with TestClient(create_app(cfg)) as app:
        enter(app)
        cid = create(app)
        assert ask(app, cid, "德国比亚迪有多少网点")["result"]["status"] == "ok"
        mem = app.post("/api/memories", json={"text": "我喜欢按城市查看售后渠道"}).json()
        app.put("/api/preferences", json=dict(chart="table", brands=["MG"]))
    with TestClient(create_app(cfg)) as app:
        assert enter(app, False)["preferences"]["chart"] == "table"
        assert "德国比亚迪" in ask(app, create(app), "我上次问了什么")["content"]
        hits = app.get("/api/conversations?search=比亚迪").json()
        assert cid in [hit["id"] for hit in hits]
        follow = ask(app, cid, "那意大利呢")["result"]
        assert follow["count"] == ask(app, create(app), "意大利比亚迪多少家")["result"]["count"]
        assert follow["chart"] == "table"
        assert "售后渠道" in ask(app, create(app), "我的记忆里喜欢按什么城市看售后渠道")["content"]
        assert app.delete("/api/memories/" + mem["id"]).is_success
        assert not app.get("/api/memories").json()


def test_routes(cfg):
    """5.2 澄清、追问、拒答、未覆盖、查询审计。"""
    with TestClient(create_app(cfg)) as app:
        enter(app)
        cid = create(app)
        assert ask(app, cid, "比亚迪多少家")["result"]["status"] == "clarification"
        res = ask(app, cid, "德国")["result"]
        assert res["route"] == "standard_query" and res["count"] > 0 and len(res["steps"]) >= 2
        data = app.get("/api/runs/" + res["run_id"]).json()
        assert data["metrics"]["tools"] == 1 and data["tools"]
        assert ask(app, cid, "荷兰有多少家网点")["result"]["status"] == "unsupported"
        assert ask(app, cid, "2020-01-31 德国有多少家网点")["result"]["status"] == "uncovered"
        assert ask(app, cid, "德国销量是多少")["result"]["status"] == "unsupported"


def test_hybrid(cfg):
    """5.3 资料上传、引用、数据与解释混合回答、删除。"""
    with TestClient(create_app(cfg)) as app:
        enter(app)
        cid = create(app)
        file = ("policy.md", "蓝港售后规则为每周四审核渠道记录。".encode(), "text/markdown")
        doc = app.post("/api/documents", files={"file": file}).json()
        assert "每周四" in ask(app, cid, "蓝港售后规则是什么")["content"]
        result = ask(app, cid, "意大利有多少家网点，并解释网点去重口径")["result"]
        assert result["count"] == 248 and result["route"] == "hybrid" and result["sources"]
        assert app.delete("/api/documents/" + doc["id"]).is_success
        assert not app.get("/api/documents").json()


def test_sql(cfg):
    """5.4 在完整工作流内校验动态分析入口。"""
    with TestClient(create_app(cfg)) as app:
        enter(app)
        cid = create(app)
        result = ask(app, cid, "德国比亚迪网点数量超过5家的城市有哪些")["result"]
        assert result["route"] == "sql_analysis" and result["status"] == "ok", result
        assert result["sql"] and result["table"]["rows"]
        follow = ask(app, cid, "那意大利呢")["result"]
        assert follow["status"] == "ok" and "HAVING" in follow["sql"]
        assert any(row[0] == "罗马" for row in follow["table"]["rows"])
        assert ask(app, cid, "那总数呢")["result"]["count"] == 89


def test_resume(cfg):
    """5.5 结束整个服务后，从检查点恢复人工批准的任务且禁止重复批准。"""
    with TestClient(create_app(cfg)) as app:
        enter(app)
        cid = create(app)
        result = ask(app, cid, "生成德国和意大利比亚迪渠道报告")["result"]
        assert result["status"] == "approval"
        path = "/api/runs/" + result["run_id"] + "/resume"
        assert app.post("/api/chat", json=dict(conversation_id=cid, message="你好")).status_code == 409
    with TestClient(create_app(cfg)) as app:
        enter(app, False)
        res = event_result(app.post(path, json={"approved": True}))["result"]
        assert len(res["table"]["rows"]) == 2 and res["report_id"]
        assert app.post(path, json={"approved": True}).status_code == 409
        assert app.delete("/api/conversations/" + cid).is_success
        assert not app.get("/api/reports").json()


def test_export(cfg):
    """5.6 生成报告、导出两种格式并提交反馈。"""
    with TestClient(create_app(cfg)) as app:
        enter(app)
        cid = create(app)
        run = ask(app, cid, "生成德国渠道分析报告")["result"]["run_id"]
        item = event_result(app.post(f"/api/runs/{run}/resume", json={"approved": True}))
        report = "/api/reports/" + item["result"]["report_id"]
        assert "渠道布局" in app.get(report + ".md").text
        assert app.get(report + ".xlsx").content[:2] == b"PK"
        url = "/api/messages/" + item["id"]
        assert app.get(url + "/export.xlsx").content[:2] == b"PK"
        assert app.post(url + "/feedback", json={"rating": 1}).is_success
        run = ask(app, cid, "再生成德国报告")["result"]["run_id"]
        assert app.post(f"/api/runs/{run}/cancel").is_success
        assert len(app.get("/api/reports").json()) == 1


def test_viewer(cfg):
    """5.7 同组织不同账号之间进行数据权限和功能权限验证。"""
    with TestClient(create_app(cfg)) as app:
        owner = enter(app)
        cid = create(app)
        body = ACCOUNT | dict(
            name="观察员", email="v-" + ACCOUNT["email"], role="viewer", markets=["DE"], brands=["MG"]
        )
        member = app.post("/api/members", json=body)
        assert member.status_code == 201 and member.json()["tenant"] == owner["tenant"]
        assert app.post("/api/auth/login", json=body).is_success
        assert app.get(f"/api/conversations/{cid}/messages").status_code == 404
        assert app.post("/api/members", json=body).status_code == 403
        key = create(app)
        assert ask(app, key, "法国MG网点多少家")["result"]["status"] != "ok"
        assert ask(app, key, "德国渠道报告")["result"]["status"] == "unsupported"
        res = ask(app, key, "德国MG网点有多少家")["result"]
        assert res["count"] and "sql" not in res
        assert app.post("/api/memories", json={"text": "test"}).status_code == 403
