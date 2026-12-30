"""V5.1 对话记忆。由学习入口调用，用真实 API 比较当前会话与另一个会话。"""

from stages.lab import ACCOUNT, ask


def run(client, cid):
    """在丢失 Cookie 后登录，接续先前话题。"""
    ask(client, cid, "德国比亚迪有多少家网点？")
    client.cookies.clear()
    client.post("/api/auth/login", json=ACCOUNT).raise_for_status()
    print("重新登录后的历史", client.get("/api/conversations").json())
    result = ask(client, cid, "那意大利呢？")
    assert result["result"]["count"] > 0
    other = client.post("/api/conversations", json={}).json()["id"]
    ask(client, other, "我上次问了什么？")
    assert ask(client, other, "那意大利呢？")["result"]["status"] == "clarification"
