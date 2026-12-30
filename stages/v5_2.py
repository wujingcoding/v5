"""V5.2 观察 LangGraph。调用实际图，比较不同问题的节点、结果与工具计数。"""

from stages.lab import ask


def run(client, cid):
    """对比澄清、查数和拒答的执行路径。"""
    for text in ["比亚迪有多少家？", "意大利", "预测下个月销量"]:
        result = ask(client, cid, text)["result"]
        run = client.get("/api/runs/" + result["run_id"]).json()
        print("路由", result["route"], "工具次数", run["metrics"]["tools"])
