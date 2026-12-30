"""应用层 ORM，供会话、权限、审计与迁移使用。网点事实表由独立仓库管理。"""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import JSON, DateTime, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.dialects.mysql import DATETIME, LONGBLOB
from sqlalchemy.orm import DeclarativeBase, Mapped
from sqlalchemy.orm import mapped_column as col


def now():
    """数据库使用 UTC 无时区时间，响应边界转换为 ISO。"""
    return datetime.now(UTC).replace(tzinfo=None)


def uid():
    """创建不含用户信息的对象 ID。"""
    return uuid4().hex


class Base(DeclarativeBase):
    """公共主键和创建时间。"""

    id: Mapped[str] = col(String(32), primary_key=True, default=uid)
    created_at: Mapped[datetime] = col(DateTime().with_variant(DATETIME(fsp=6), "mysql"), default=now)


class Tenant(Base):
    """一个客户组织。"""

    __tablename__ = "tenants"
    name: Mapped[str] = col(String(100))


class User(Base):
    """演示版每位用户只归属一个组织。角色和数据范围独立。"""

    __tablename__ = "users"
    tenant: Mapped[str] = col(String(32), index=True)
    name: Mapped[str] = col(String(60))
    email: Mapped[str] = col(String(254), unique=True)
    password: Mapped[str] = col(String(256))
    role: Mapped[str] = col(String(20), default="analyst")
    markets: Mapped[list] = col(JSON)
    brands: Mapped[list] = col(JSON)
    preferences: Mapped[dict] = col(JSON, default=lambda: dict(brands=[], chart="auto"))


class Login(Base):
    """仅保存随机登录令牌的摘要和过期时间。"""

    __tablename__ = "logins"
    digest: Mapped[str] = col(String(64), unique=True)
    user_id: Mapped[str] = col(String(32), index=True)
    expires: Mapped[datetime] = col(DateTime)


class Private(Base):
    """所有个人记录按租户和用户共同校验。"""

    __abstract__ = True
    tenant: Mapped[str] = col(String(32), index=True)
    user_id: Mapped[str] = col(String(32), index=True)


class Conversation(Private):
    """最后一次成功计划或部分条件，以及有界会话摘要。"""

    __tablename__ = "conversations"
    title: Mapped[str] = col(String(120), default="新对话")
    previous: Mapped[dict] = col(JSON, default=dict)
    summary: Mapped[str] = col(Text, default="")
    updated_at: Mapped[datetime] = col(
        DateTime().with_variant(DATETIME(fsp=6), "mysql"), default=now, index=True
    )
    active_run: Mapped[str | None] = col(String(32), nullable=True)


class Entry(Private):
    """会话内原始问题与最终回答。"""

    __tablename__ = "messages"
    conversation_id: Mapped[str] = col(String(32), index=True)
    role: Mapped[str] = col(String(16))
    content: Mapped[str] = col(Text)
    result: Mapped[dict | None] = col(JSON, nullable=True)


class Run(Private):
    """每轮任务对应单独的图线程，审批时复用。"""

    __tablename__ = "agent_runs"
    conversation_id: Mapped[str] = col(String(32), index=True)
    question: Mapped[str] = col(Text)
    status: Mapped[str] = col(String(20), index=True)
    deadline: Mapped[datetime] = col(DateTime)
    metrics: Mapped[dict] = col(JSON, default=dict)
    scope: Mapped[dict] = col(JSON, default=dict)


class Artifact(Private):
    """保留生成报告和导出表格，关联原会话。"""

    __tablename__ = "reports"
    conversation_id: Mapped[str] = col(String(32), index=True)
    title: Mapped[str] = col(String(120))
    text: Mapped[str] = col(Text)
    data: Mapped[dict] = col(JSON)


class Document(Private):
    """保存私有文档原始内容及索引信息，允许重建。"""

    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("user_id", "name", "kind"),)
    name: Mapped[str] = col(String(180))
    kind: Mapped[str] = col(String(16))
    index_id: Mapped[str] = col(String(100))
    content: Mapped[bytes] = col(LargeBinary().with_variant(LONGBLOB(), "mysql"))
    chunks: Mapped[int]


class Feedback(Private):
    """每个用户对消息的评价。"""

    __tablename__ = "feedback"
    message_id: Mapped[str] = col(String(32), unique=True)
    rating: Mapped[int]
    comment: Mapped[str] = col(Text)


class Event(Private):
    """工具调用与 SQL 审计，不写入查询结果明细。"""

    __tablename__ = "tool_calls"
    run_id: Mapped[str] = col(String(32), index=True)
    tool: Mapped[str] = col(String(64))
    detail: Mapped[dict] = col(JSON)
