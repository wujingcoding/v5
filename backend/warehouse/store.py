"""合成网点仓库。SQLAlchemy 绑定服务端范围，Agent 通过 run 与 analyze 调用。"""
import asyncio
from collections import defaultdict
from contextlib import nullcontext
from threading import Lock
from time import monotonic

from sqlalchemy import bindparam, create_engine, event, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import StaticPool

from backend.text_to_sql.catalog import metadata
from backend.text_to_sql.generator import generate
from backend.text_to_sql.validator import UnsafeSQL, validate_sql
from backend.warehouse.models import VIEW, coverage, snapshots
from backend.warehouse.query import InvalidScope, parameters, scope_sql
from backend.warehouse.standard import response, statement, table


def readonly(db, record, proxy):
    """每次领取连接重新启用只读策略与查询时间预算。"""
    if hasattr(db, "set_progress_handler"):
        db.execute("PRAGMA query_only=ON")
        deadline = monotonic() + 3
        db.set_progress_handler(lambda: int(monotonic() > deadline), 10000)
    else:
        with db.cursor() as cur:
            cur.execute("SET SESSION TRANSACTION READ ONLY")
            cur.execute("SET SESSION MAX_EXECUTION_TIME=3000")


def prepare_engine(url):
    """SQLite 快速体验模式只生成本地样本，MySQL 数据库需先由独立实例初始化。"""
    options = {}
    if url in {"sqlite://", "sqlite:///:memory:"}:
        options = {"poolclass": StaticPool, "connect_args": {"check_same_thread": False}}
    engine = create_engine(url, pool_pre_ping=True, **options)
    if engine.dialect.name == "sqlite":
        from backend.warehouse.seed import seed
        seed(engine)
    event.listen(engine, "checkout", readonly)
    return engine


def execute(conn, sql, params):
    """统一处理日期、国家、品牌的动态参数列表，值和 SQL 文本严格分开。"""
    bound = text(sql).bindparams(*(bindparam(name, expanding=True) for name in ("dates", "countries", "brands")))
    return conn.execute(bound, params)


def cost_check(conn, sql, params):
    """MySQL 限制扫描行数估算，SQLite 限制计划节点数，二者均另有时间预算。"""
    if conn.dialect.name == "mysql":
        plans = execute(conn, "EXPLAIN " + sql, params).mappings().all()
        if sum(int(x["rows"] or 0) for x in plans) > 1000000:
            raise UnsafeSQL("预计扫描量超出预算，请缩小市场或日期范围。")
    else:
        plan = execute(conn, "EXPLAIN QUERY PLAN " + sql, params).all()
        if len(plan) > 40:
            raise UnsafeSQL("查询计划过长，请简化分析。")


class Warehouse:
    """缓存每期授权清单，按请求绑定用户范围。所有演示客户使用同一份公共合成数据。"""

    metadata = staticmethod(metadata)

    def __init__(self, warehouse_url="sqlite:///:memory:"):
        """初始化连接和覆盖目录，禁用其他数据集以防误连。"""
        self.engine = prepare_engine(warehouse_url)
        self.lock = Lock() if isinstance(self.engine.pool, StaticPool) else nullcontext()
        self._coverage = defaultdict(lambda: defaultdict(set))
        with self.engine.connect() as conn:
            dates = dict(conn.execute(select(snapshots.c.snapshot_id, snapshots.c.as_of)
                                      .where(snapshots.c.source == "synthetic")).all())
            for row in conn.execute(select(coverage)):
                self._coverage[dates[row.snapshot_id]][row.country_code].add(row.brand)
        self.dates = sorted(self._coverage)
        self.as_of = self.dates[-1]

    def close(self):
        """由应用生命周期或测试负责释放连接池。"""
        self.engine.dispose()

    def _read(self, query, params, sql):
        """实际执行与计划检查共用范围。内存 SQLite 共享连接，短时互斥访问。"""
        full = scope_sql(params, details=query.action == "list") + sql
        count = None
        if query.action == "analysis" and self.engine.dialect.name == "mysql":
            # 直接使用聚合视图定义，EXPLAIN 不需要额外的 SHOW VIEW 授权。
            full = full.replace("FROM dealer_outlets_view d", f"FROM ({VIEW}) d", 1)
        with self.lock, self.engine.connect() as conn:
            if query.action == "analysis":
                cost_check(conn, full, params)
            if query.action == "list" or (query.action == "count" and query.group_by_city):
                total_sql = scope_sql(params) + "SELECT COUNT(*) FROM scoped_outlets"
                count = execute(conn, total_sql, params).scalar_one()
            result = execute(conn, full, params)
            return table(query, params, sql, result.keys(), result.fetchmany(50), count)

    def run(self, query, scope):
        """标准查询直接绑定参数，覆盖查询只取权限定界后的缓存。"""
        if query.action == "analysis":
            return response("unsupported", "请通过分析路径生成候选。", self.as_of)
        try:
            params = parameters(query, scope, self.dates, self._coverage)
            if query.action == "coverage":
                period = params["dates"][-1]
                rows = [[c, "、".join(sorted(set(params["brands"]) & self._coverage[period][c]))]
                        for c in params["countries"]]
                return response("ok", "当前授权市场与品牌", period, ["市场", "品牌"], rows)
            return self._read(query, params, statement(query, params))
        except InvalidScope as error:
            return response(error.status, str(error), self.as_of)
        except SQLAlchemyError:
            return response("unsupported", "数据查询暂不可用。", self.as_of)

    async def analyze(self, question, query, scope, ask=None, context=""):
        """检查权限后才调用模型。仅重新生成合规的只读分析，数据库内部错误不回传网关。"""
        query = query.model_copy(update={"action": "analysis"})
        try:
            params = parameters(query, scope, self.dates, self._coverage)
        except InvalidScope as error:
            return response(error.status, str(error), self.as_of)
        feedback = {}
        for attempt in range(1, 4 if ask else 2):
            candidate = ""
            try:
                candidate = await generate(ask, question, query.months, context, feedback)
                sql = validate_sql(candidate, self.engine.dialect.name)
                result = await asyncio.to_thread(self._read, query, params, sql)
                return dict(result, attempts=attempt, mode="model" if ask else "offline")
            except UnsafeSQL as error:
                hint = str(error)
            except SQLAlchemyError:
                hint = "查询未能执行，请检查聚合与分组字段，并简化查询。"
            if not candidate.lower().startswith("select"):
                break
            feedback = {"hint": hint, "previous": candidate[:2000]}
        return dict(response("unsupported", hint, self.as_of), attempts=attempt)
