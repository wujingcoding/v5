"""V5.6 报告交付。由学习入口调用，用真实下载接口检查生成文件。"""

from stages.lab import ask, show_stream


def run(client, cid):
    """下载至内存，展示报告正文和 Excel 大小并提交评价。"""
    run = ask(client, cid, "对比德国比亚迪和大众，生成渠道报告")["result"]["run_id"]
    item = show_stream(client.post(f"/api/runs/{run}/resume", json={"approved": True}))
    url = "/api/reports/" + item["result"]["report_id"]
    print(client.get(url + ".md").text)
    data = client.get(url + ".xlsx").content
    print("Excel 字节数", len(data))
    assert data.startswith(b"PK")
    client.post("/api/messages/" + item["id"] + "/feedback", json={"rating": 1}).raise_for_status()
