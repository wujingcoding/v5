"""V5.3 RAG。通过 API 获取引用片段，同时核对结构化数值来自仓库。"""

from stages.lab import ask


def run(client, cid):
    """验证模型不参与计数，打印回答背后的引用文件。"""
    item = ask(client, cid, "意大利有多少家网点？并解释网点去重口径。")
    result = item["result"]
    print("仓库计数", result["count"])
    for source in result["sources"]:
        print("引用", source["source"], source["section"])
    assert result["count"] == 248 and result["sources"]
