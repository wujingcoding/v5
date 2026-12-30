"""V5.4 观察 SQL 生成。由学习入口调用，离线使用可组合条件，在线生成由模型适配器负责。"""

from stages.lab import ask


def run(client, cid):
    """对比固定计数和多指标聚合的 SQL 形状。"""
    for text in ["意大利有多少家网点？", "意大利网点数量超过30家且售后占比低于35%的城市有哪些？"]:
        result = ask(client, cid, text)["result"]
        print("路由", result["route"], "候选语句", result["sql"])
        print(result["table"])
    assert result["route"] == "sql_analysis" and result["status"] == "ok"
