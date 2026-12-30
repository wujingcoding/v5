"""Alembic 使用与 V5 应用一致的配置，凭据不写入 ini。"""

from alembic import context
from sqlalchemy import create_engine

from backend.core.config import load
from backend.database.models import Base

cfg = load()
cfg.home.mkdir(parents=True, exist_ok=True)
engine = create_engine(cfg.database_url)
with engine.connect() as conn:
    context.configure(connection=conn, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()
