"""只加载 V5 的配置。由 FastAPI、迁移脚本和隔离测试调用，不沿用旧项目凭据。"""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]


@dataclass
class Settings:
    """默认独立文件模式。显式指定 MYSQL 或 URL 才使用 V5 的独立实例。"""

    home: Path = ROOT / ".local"
    database_url: str = ""
    warehouse_url: str = ""
    checkpoint_url: str = ""
    mode: str = "demo"
    gateway: str = ""
    model: str = ""
    key: str = ""
    model_format: str = "tool"
    redis_url: str = ""
    secure_cookie: bool = False
    deep: bool = False
    mcp: bool = False
    timeout: int = 120
    trace_url: str = ""
    trace_auth: str = ""
    testing: bool = False

    def __post_init__(self):
        """把应用表、只读网点和工作流状态分开。"""
        self.database_url = self.database_url or f"sqlite:///{self.home}/app.sqlite"
        self.warehouse_url = self.warehouse_url or f"sqlite:///{self.home}/outlets.sqlite"
        self.checkpoint_url = self.checkpoint_url or str(self.home / "graph.sqlite")
        if self.mode not in {"demo", "qwen"} or self.model_format not in {"tool", "json"}:
            raise ValueError("请核对 AGENT_MODE 与 QWEN_PLAN_FORMAT")
        if self.mode == "qwen" and not all((self.model, self.key, self.gateway)):
            raise ValueError("请配置独立的 Qwen 网关、模型及密钥")


def database_urls(get):
    """只有明确选择外部模式才允许读取系统的连接地址。"""
    urls = ["", "", ""]
    if get("V5_DB") == "external":
        urls = [get(key) for key in ("DATABASE_URL", "WAREHOUSE_URL", "CHECKPOINT_URL")]
        if not all(urls):
            raise ValueError("外部模式必须明确配置全部三个连接。")
    if get("V5_DB") == "mysql":
        from backend.warehouse.instance import connect, url

        connect("data").close()
        urls = [url(key) for key in ("app", "data", "checkpoint")]
    return urls


def load():
    """环境变量覆盖 V5 .env，禁止向父目录查找。"""
    env = {**dotenv_values(ROOT / ".env"), **os.environ}
    home = Path(env.get("V5_HOME", ROOT / ".local")).resolve()

    def get(key):
        """将空配置统一转为空字符串。"""
        return env.get(key) or ""

    return Settings(
        home,
        *database_urls(get),
        mode=get("AGENT_MODE") or "demo",
        gateway=get("QWEN_API_URL"),
        key=get("QWEN_API_KEY"),
        model=get("QWEN_DEFAULT_MODEL") or "aiyy-dashscope/qwen-plus",
        model_format=get("QWEN_PLAN_FORMAT") or "tool",
        redis_url=get("REDIS_URL"),
        secure_cookie=get("SECURE_COOKIE") == "1",
        deep=get("DEEP_AGENTS") == "1",
        mcp=get("ENABLE_MCP") == "1",
        timeout=int(get("TASK_TIMEOUT") or "120"),
        trace_url=get("OTEL_ENDPOINT"),
        trace_auth=get("OTEL_AUTH"),
    )
