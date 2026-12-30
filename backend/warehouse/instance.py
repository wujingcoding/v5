"""独立 MySQL 8 实例管理入口。终端和应用使用，凭据仅在 V5 的 .local 下。"""
import argparse
import json
import re
import secrets
import shutil
import socket
import subprocess
import time
from pathlib import Path

import pymysql
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

HOME = Path(__file__).resolve().parents[2] / ".local"
DATA = HOME / "mysql"
CONFIG = HOME / "instance.json"
INIT = HOME / "bootstrap.sql"
PID = HOME / "mysql.pid"
ROLES = ("app", "data", "checkpoint", "test")


def settings():
    """核对路径并读取本项目专属配置。"""
    if any(path.resolve() != path for path in (HOME, CONFIG, DATA, INIT, PID)):
        raise RuntimeError("实例路径不能重定向。")
    cfg = json.loads(CONFIG.read_text(encoding="utf8"))
    if not 10240 <= cfg["port"] <= 65535 or not all(re.fullmatch("[a-f0-9]{48}", cfg[k]) for k in (*ROLES, "root")):
        raise ValueError("实例配置无效。")
    return cfg


def configure(port):
    """首次生成随机口令，保留已有实例。"""
    if HOME.resolve() != HOME or not 10240 <= port <= 65535:
        raise SystemExit("请使用本项目 .local 和独立高位端口。")
    HOME.mkdir(exist_ok=True)
    if not CONFIG.exists():
        cfg = dict(port=port, **{role: secrets.token_hex(24) for role in (*ROLES, "root")})
        with CONFIG.open("x", encoding="utf8") as stream:
            json.dump(cfg, stream)
    return settings()


def connect(role):
    """连接前检查 PID，连接后校验服务端目录和 PID 文件。仅供实例管理使用。"""
    cfg = settings()
    if not PID.exists():
        raise RuntimeError("V5 MySQL 未启动。")
    db = pymysql.connect(host="127.0.0.1", port=cfg["port"], charset="utf8mb4", connect_timeout=2,
                         user="root" if role == "root" else f"v5_{role}", password=cfg[role])
    with db.cursor() as cur:
        cur.execute("SELECT @@datadir, @@pid_file")
        directory, path = cur.fetchone()
        if Path(directory).resolve() != DATA or Path(path).resolve() != PID:
            db.close()
            raise RuntimeError("端口上的数据库不是 V5 独立实例。")
    return db


def url(role):
    """按职责返回 SQLAlchemy URL，口令不可写入日志。"""
    if role not in ROLES:
        raise ValueError("应用不能申请管理权限。")
    cfg = settings()
    return URL.create("mysql+pymysql", host="127.0.0.1", port=cfg["port"], database=f"dealer_v5_{role}",
                      username=f"v5_{role}", password=cfg[role], query={"charset": "utf8mb4"}).render_as_string(False)


def prepare(executable, cfg):
    """首次启动配置四个隔离库。数据查询账号仅能 SELECT。"""
    if DATA.exists():
        return
    lines = [f"ALTER USER 'root'@'localhost' IDENTIFIED BY '{cfg['root']}';"]
    for role in ROLES:
        database = f"dealer_v5_{role}"
        name = database.replace("_", r"\_")
        user = f"'v5_{role}'@'127.0.0.1'"
        grant = "SELECT" if role == "data" else "ALL"
        lines.extend([f"CREATE DATABASE IF NOT EXISTS {database} CHARACTER SET utf8mb4;",
                      f"CREATE USER IF NOT EXISTS {user} IDENTIFIED BY '{cfg[role]}';",
                      f"GRANT {grant} ON `{name}`.* TO {user};"])
    INIT.write_text("\n".join(lines) + "\n", encoding="ascii")
    subprocess.run([executable, "--no-defaults", "--initialize-insecure", f"--datadir={DATA}", "--console"],
                   cwd=HOME, check=True, creationflags=subprocess.CREATE_NO_WINDOW)


def launch(executable, cfg):
    """不注册系统服务，不加载系统 my.ini，不暴露外部网卡。"""
    args = [executable, "--no-defaults", f"--datadir={DATA}", "--bind-address=127.0.0.1", "--no-monitor",
            "--mysqlx=OFF", "--skip-log-bin", "--secure-file-priv=NULL", f"--port={cfg['port']}",
            f"--pid-file={PID}", f"--log-error={HOME / 'mysql.log'}", "--innodb-buffer-pool-size=64M"]
    if INIT.exists():
        args.append(f"--init-file={INIT}")
    return subprocess.Popen(args, cwd=HOME, creationflags=subprocess.CREATE_NO_WINDOW,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def initialize():
    """只用管理账号为本项目的合成仓库建表，不向业务查询层提供写权限。"""
    from backend.warehouse.seed import seed
    db = connect("root")
    db.select_db("dealer_v5_data")
    engine = create_engine("mysql+pymysql://", creator=lambda: db)
    try:
        seed(engine)
    finally:
        engine.dispose()


def start(cfg):
    """绑定预检，核实新进程 PID，独立实例就绪后导入合成快照。"""
    executable = shutil.which("mysqld")
    if not executable:
        raise SystemExit("请将 MySQL 8 的 bin 目录加入 PATH。")
    if PID.exists():
        connect("data").close()
        initialize()
        return
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", cfg["port"]))
    prepare(executable, cfg)
    process = launch(executable, cfg)
    for _ in range(120):
        time.sleep(0.5)
        if process.poll() is not None:
            break
        if PID.exists() and PID.read_text().strip() == str(process.pid):
            try:
                connect("data").close()
            except pymysql.err.OperationalError:
                continue
            INIT.unlink(missing_ok=True)
            initialize()
            print("Dealer V5 MySQL ready", cfg["port"])
            return
    raise SystemExit("V5 未就绪，请检查 .local/mysql.log。")


def stop():
    """仅在实例身份校验通过后请求关闭。"""
    with connect("root") as db, db.cursor() as cursor:
        cursor.execute("SHUTDOWN")
    for _ in range(60):
        if not PID.exists():
            print("V5 MySQL 已关闭。")
            return
        time.sleep(0.5)
    raise SystemExit("仍在关闭中，请查看日志。")


def main():
    """管理 Windows 本地实例，命令首次配置时才会设置端口。"""
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["config", "start", "stop", "status"])
    parser.add_argument("--port", type=int, default=33405)
    args = parser.parse_args()
    if args.command == "stop":
        stop()
    elif args.command == "status":
        if PID.exists():
            connect("data").close()
            print("V5 MySQL 运行中", settings()["port"])
        else:
            print("V5 MySQL 未启动")
    elif args.command == "start":
        start(configure(args.port))
    else:
        print("V5 MySQL port", configure(args.port)["port"])


if __name__ == "__main__":
    main()
