"""工作流持久化。FastAPI 启动时建立异步检查点，按 run_id 隔离可恢复任务。"""

from contextlib import asynccontextmanager


@asynccontextmanager
async def checkpoint(url):
    """本地 SQLite；独立实例使用社区 MySQL saver。"""
    if url.startswith("mysql"):
        from langgraph.checkpoint.mysql.asyncmy import AsyncMySaver

        manager = AsyncMySaver.from_conn_string(url.replace("mysql+pymysql", "mysql+asyncmy"))
    else:
        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

        manager = AsyncSqliteSaver.from_conn_string(url)
    async with manager as saver:
        await saver.setup()
        yield saver
