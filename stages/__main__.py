"""阶段学习入口。用 pytest 驱动真实 API，按参数只运行选定阶段的验收场景。"""

import argparse
import os
import subprocess
import sys
from pathlib import Path

STAGES = {
    "5.0": ("identity", "登录与数据隔离", "backend/api/auth.py"),
    "5.1": ("persist", "历史、偏好、记忆", "backend/memory/history.py"),
    "5.2": ("routes", "LangGraph 路由与 SSE", "backend/agent/graph.py"),
    "5.3": ("hybrid", "带引用的混合查询", "backend/rag/service.py"),
    "5.4": ("sql", "动态分析与 SQL 权限", "backend/warehouse/store.py"),
    "5.5": ("resume", "人工审批与重启续跑", "backend/analysis/report.py"),
    "5.6": ("export", "报告、反馈与导出", "backend/api/reports.py"),
    "5.7": ("viewer", "受限账号与质量回归", "evaluation/run.py"),
}


def main():
    """按阶段执行独立测试，5.7 额外运行离线评测。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", nargs="?", choices=[*STAGES, "all"])
    parser.add_argument("--demo", action="store_true", help="展示每一步提问、工具与结果")
    args = parser.parse_args()
    option = args.stage
    root = Path(__file__).resolve().parents[1]
    env = dict(os.environ, TEST_NEW_V5_MYSQL="0", V5_TEST_MYSQL="0", PYTHONUTF8="1")
    for number, (case, title, source) in STAGES.items():
        if not option or option in ("all", number):
            print(number, title, source, flush=True)
            if args.demo:
                from stages.lab import demo

                demo(number)
    if not option or args.demo:
        return
    spec = "tests/test_app.py" if option == "all" else "tests/test_app.py::test_" + STAGES[option][0]
    command = [sys.executable, "-m", "pytest", "-q", spec]
    if option in ("all", "5.4"):
        command.append("tests/test_warehouse.py")
    if option in ("all", "5.3"):
        command.append("tests/test_rag_service.py")
    if option in ("all", "5.5"):
        command.append("tests/test_integrations.py")
    subprocess.run(command, cwd=root, env=env, check=True)
    if option in ("all", "5.7"):
        subprocess.run([sys.executable, "-m", "evaluation.run"], cwd=root, env=env, check=True)


if __name__ == "__main__":
    main()
