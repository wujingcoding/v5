"""构建应用连接池，供 FastAPI 和隔离测试使用。真实部署使用 Alembic。"""

from fastapi import HTTPException, Request
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from backend.database.models import Base


def factory(settings):
    """文件模式首次启动自动建表。MySQL 由迁移命令建表。"""
    engine = create_engine(settings.database_url, pool_pre_ping=True)
    if engine.dialect.name == "sqlite":
        Base.metadata.create_all(engine)
    return sessionmaker(engine, expire_on_commit=False)


def owner(user):
    """只从已经验证的身份派生数据范围。"""
    return dict(tenant=user.tenant, user_id=user.id)


def owned(cls, user):
    """每次按租户及身份筛选资源。"""
    return select(cls).filter_by(**owner(user))


def require(db, cls, user, key):
    """对象不存在和越权返回相同状态。"""
    obj = db.scalar(owned(cls, user).where(cls.id == key))
    if not obj:
        raise HTTPException(404, "对象不存在或不可访问")
    return obj


def session(request: Request):
    """供普通接口使用的短连接，流式任务另建事务。"""
    with request.app.state.db() as db:
        yield db
