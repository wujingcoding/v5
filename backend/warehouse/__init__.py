"""网点业务查询入口。无导入副作用，服务端传入授权范围和业务问题。"""
from backend.warehouse.query import Query, Scope
from backend.warehouse.store import Warehouse

__all__ = ["Query", "Scope", "Warehouse"]
