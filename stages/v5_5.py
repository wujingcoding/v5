"""V5.5 审批和多步分析。由学习入口调用，通过两个 HTTP 请求体验中断与恢复。"""

from stages.lab import ask, show_stream


def run(client, cid):
    """暂停前不执行查询，同意后逐个市场读取两个指标。"""
    result = ask(client, cid, "对德国、法国、意大利的比亚迪生成渠道报告")["result"]
    url = "/api/runs/" + result["run_id"]
    print("确认之前", client.get(url).json()["metrics"])
    item = show_stream(client.post(url + "/resume", json={"approved": True}))
    print("执行之后", client.get(url).json()["metrics"])
    assert len(item["result"]["table"]["rows"]) == 3
