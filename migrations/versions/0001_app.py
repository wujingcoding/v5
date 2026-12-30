"""首次应用表建库，既有 SQLite 本地模式也可以安全登记初始版本。"""

from alembic import op

from backend.database.models import Base

revision = "0001_app"
down_revision = None


def upgrade():
    """仅创建缺失的 V5 应用对象。"""
    Base.metadata.create_all(bind=op.get_bind(), checkfirst=True)


def downgrade():
    """不提供含客户数据的自动删表操作。"""
    raise RuntimeError("请通过受控备份还原初始库")
