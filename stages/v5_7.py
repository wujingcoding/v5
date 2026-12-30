"""V5.7 权限与审计。由学习入口调用，用同一组织的两个账号测试隔离。"""

from stages.lab import ACCOUNT, ask


def run(client, cid):
    """验证受限用户不能读取组织管理员的会话、查询未授权市场或查看 SQL。"""
    body = ACCOUNT | dict(
        name="成员", email="member@example.com", role="viewer", markets=["DE"], brands=["MG"]
    )
    client.post("/api/members", json=body).raise_for_status()
    client.post("/api/auth/login", json=body).raise_for_status()
    response = client.get(f"/api/conversations/{cid}/messages")
    print("尝试读取他人会话", response.status_code)
    assert response.status_code == 404
    new = client.post("/api/conversations", json={}).json()["id"]
    assert ask(client, new, "法国MG有多少家？")["result"]["status"] == "unsupported"
    result = ask(client, new, "德国MG有多少家？")["result"]
    print("用户可见指标", client.get("/api/runs/" + result["run_id"]).json())
    assert result["count"] and "sql" not in result
