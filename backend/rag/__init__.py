"""V5 的检索入口。依赖 Qdrant 与混合排序，由服务、SQL 规划器和评测调用。"""
from .service import Knowledge

__all__ = ["Knowledge"]
