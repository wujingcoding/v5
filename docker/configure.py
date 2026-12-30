"""为本机 Compose 首次部署生成独立口令及服务配置。只依赖 Python 标准库，由管理员调用。"""
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOME = ROOT / ".local" / "docker"
ROLES = {
    "app": ("app", "SELECT, INSERT, UPDATE, DELETE"),
    "data": ("data", "SELECT"),
    "checkpoint": ("checkpoint", "SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX"),
    "migrate": ("app", "ALL"),
    "seed": ("data", "ALL"),
}


def mysql_bootstrap(passwords):
    """每个角色仅访问单个库，迁移与建表账号只提供给一次性容器。"""
    lines = [f"CREATE DATABASE dealer_v5_{db} CHARACTER SET utf8mb4;" for db in ("app", "data", "checkpoint")]
    for role, (database, grant) in ROLES.items():
        account = f"'v5_{role}'@'%'"
        name = f"dealer_v5_{database}".replace("_", r"\_")
        lines.append(f"CREATE USER {account} IDENTIFIED BY '{passwords[role]}';")
        lines.append(f"GRANT {grant} ON `{name}`.* TO {account};")
    return "\n".join(lines) + "\n"


def configure():
    """项目私有目录仅当前用户可进入。保留已有凭据，部分缺失时拒绝重置。"""
    if HOME.resolve() != HOME:
        raise SystemExit("实例目录不能重定向。")
    files = {key: secrets.token_hex(24) for key in ("mysql_root", *ROLES, "redis", "qdrant")}
    files["bootstrap.sql"] = mysql_bootstrap(files)
    files["redis.conf"] = f"requirepass {files['redis']}\nsave \"\"\nappendonly no\n"
    files["qdrant.yaml"] = f"service:\n  api_key: '{files['qdrant']}'\n"
    files["qwen_key"] = ""
    if HOME.exists():
        missing = [name for name in files if not (HOME / name).is_file()]
        if missing:
            raise SystemExit("请从该实例备份恢复缺失的配置文件 " + ", ".join(missing))
        print("沿用现有 .local/docker 配置。")
        return
    HOME.mkdir(mode=0o700, parents=True)
    for name, content in files.items():
        path = HOME / name
        with path.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
        # Compose 按文件挂载，各容器运行用户不同，宿主机由上级 0700 目录保护。
        path.chmod(0o644)
    print("已生成 .local/docker 独立配置，勿提交或分享。")


if __name__ == "__main__":
    configure()
