"""V5.0 启动与身份。由 stages.lab 调用，通过 HTTP 确认服务端如何识别用户。"""


def run(client, cid):
    """对比携带 Cookie 和退出后的同一个请求。"""
    me = client.get("/api/me").json()
    print("登录后", me["name"], me["role"], me["markets"])
    print("刚创建的会话", cid)
    client.post("/api/auth/logout")
    response = client.get("/api/conversations")
    print("注销后", response.status_code, response.json())
    assert response.status_code == 401
