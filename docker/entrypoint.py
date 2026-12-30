"""V5 部署入口。Compose 为初始化和运行容器分别挂载密钥，Alembic 与应用使用各自账号。"""
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx


def secret(name):
    """从 Compose 仅为本服务挂载的文件读取口令。"""
    return (Path("/run/secrets") / name).read_text(encoding="utf-8").strip()


def mysql_url(role, database):
    """使用独立服务名和安装脚本生成的十六进制密码构造内部连接地址。"""
    return f"mysql+pymysql://v5_{role}:{secret(role)}@mysql:3306/dealer_v5_{database}?charset=utf8mb4"


def initialize():
    """应用表使用版本迁移，网点仓库只在没有快照时导入合成样本。"""
    # 迁移只连接应用库。配置校验需要三个地址，但 init 无须持有检查点角色的密码。
    os.environ.update(
        DATABASE_URL=mysql_url("migrate", "app"),
        WAREHOUSE_URL=mysql_url("seed", "data"),
        CHECKPOINT_URL="mysql+asyncmy://mysql:3306/dealer_v5_checkpoint",
    )
    subprocess.run(["alembic", "upgrade", "head"], check=True)
    os.environ.pop("DATABASE_URL")
    os.environ["WAREHOUSE_SEED_URL"] = os.environ.pop("WAREHOUSE_URL")
    subprocess.run([sys.executable, "-m", "backend.warehouse.seed"], check=True)


def wait_for_index():
    """在应用初始化知识库前，等待 Qdrant 可以接受已认证的请求。"""
    headers = {"api-key": os.environ["QDRANT_API_KEY"]}
    with httpx.Client(timeout=2, trust_env=False) as client:
        for _ in range(45):
            try:
                reply = client.get(os.environ["QDRANT_URL"] + "/collections", headers=headers)
                if reply.is_success:
                    return
                if reply.status_code in (401, 403):
                    raise SystemExit("Qdrant 凭据不匹配。")
            except httpx.TransportError:
                pass
            time.sleep(2)
    raise SystemExit("等待 Qdrant 就绪超时。")


def serve():
    """把已有配置映射到 V5 连接参数，再交给 Uvicorn 使用同源前端和 API。"""
    os.environ.update(
        DATABASE_URL=mysql_url("app", "app"),
        WAREHOUSE_URL=mysql_url("data", "data"),
        CHECKPOINT_URL=mysql_url("checkpoint", "checkpoint"),
        REDIS_URL=f"redis://:{secret('redis')}@redis:6379/0",
        QDRANT_URL="http://qdrant:6333",
        QDRANT_API_KEY=secret("qdrant"),
    )
    if os.environ.get("AGENT_MODE") == "qwen":
        os.environ["QWEN_API_KEY"] = secret("qwen_key")
    wait_for_index()
    os.execlp("uvicorn", "uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8115")


if __name__ == "__main__":
    if sys.argv[1:] == ["init"]:
        initialize()
    elif sys.argv[1:] == ["serve"]:
        serve()
    else:
        raise SystemExit("仅支持 init 和 serve 两个命令。")
