"""校验模型候选的 SQLGlot 语法树。仅允许授权逻辑表上的单层聚合，生成器与测试调用。"""
import re

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from backend.text_to_sql.catalog import FIELDS

ALLOWED = {
    "select", "alias", "column", "identifier", "literal", "table", "from", "where", "group", "having",
    "order", "ordered", "limit", "paren", "star", "distinct", "and", "or", "not", "between", "in",
    "eq", "neq", "gte", "gt", "lte", "lt", "add", "sub", "mul", "div", "neg", "round", "nullif",
    "count", "sum", "max", "min", "avg", "case", "if", "window", "null",
}
AGGREGATES = {"count", "sum", "max", "min", "avg"}


class UnsafeSQL(ValueError):
    """仅向上游暴露可公开的校验提示。"""


def parse_one(sql):
    """先限制文本长度和复杂度，再按 MySQL 方言解析一条语句。"""
    if len(sql) > 2000 or sql.count("(") > 32 or sql.count(",") > 40:
        raise UnsafeSQL("查询过长或过于复杂。")
    if any(token in sql for token in (";", "--", "#", "/*", "*/", "@", "\\", ":", "?", "\x00")):
        raise UnsafeSQL("请只提交一条不含注释、变量、参数和分号的 SELECT。")
    try:
        statements = sqlglot.parse(sql, read="mysql")
    except (SqlglotError, RecursionError, ValueError) as exc:
        raise UnsafeSQL("MySQL 语法解析失败。") from exc
    if len(statements) != 1 or not isinstance(statements[0], exp.Select):
        raise UnsafeSQL("仅允许单条 SELECT。")
    return statements[0]


def check_structure(tree):
    """白名单限制语句形态、表、花费规模和可选修饰符。"""
    nodes = list(tree.walk())
    if len(nodes) > 180 or len(tree.expressions) > 12 or any(n.key not in ALLOWED for n in nodes):
        raise UnsafeSQL("仅允许简单聚合、条件、分组、排序及窗口占比。")
    if any(tree.args.get(key) for key in ("kind", "hint", "operation_modifiers", "exclude")):
        raise UnsafeSQL("禁止 SELECT 修饰指令。")
    tables = list(tree.find_all(exp.Table))
    if len(tables) != 1 or tables[0].name != "scoped_outlets" or set(tables[0].args) != {"this"}:
        raise UnsafeSQL("只允许读取 scoped_outlets，禁止指定库名、其他表或表别名。")
    if len(list(tree.find_all(exp.Select))) != 1 or not any(n.key in AGGREGATES for n in nodes):
        raise UnsafeSQL("只支持单层汇总，不支持子查询或原始明细。")
    for star in tree.find_all(exp.Star):
        if not isinstance(star.parent, exp.Count) or any(star.args.values()):
            raise UnsafeSQL("仅可在 COUNT(*) 中使用星号。")
    for window in tree.find_all(exp.Window):
        if window.this.key not in AGGREGATES or window.args.get("alias"):
            raise UnsafeSQL("只支持聚合窗口。")


def check_fields(tree):
    """限制输出列别名、可访问字段和常量，避免依赖方言特定的字符串拼接。"""
    aliases = {item.alias for item in tree.expressions if item.alias}
    for name in aliases:
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,39}", name):
            raise UnsafeSQL("列别名请使用字母、数字和下划线。")
    for col in tree.find_all(exp.Column):
        alias = col.name in aliases and col.find_ancestor(exp.Order, exp.Having) is not None
        if col.table or col.db or col.catalog or not (col.name in FIELDS or alias):
            raise UnsafeSQL("存在未授权的字段。")
    for atom in tree.find_all(exp.Literal):
        if atom.is_string:
            if not re.fullmatch(r"[ A-Za-z0-9_\-\u4e00-\u9fff]{1,48}", atom.this):
                raise UnsafeSQL("仅允许简单的业务取值。")
        elif not re.fullmatch(r"\d{1,9}(?:\.\d{1,8})?", atom.this):
            raise UnsafeSQL("数值超出范围。")


def check_grouping(tree):
    """检查输出粒度，防止 SQLite 在无 GROUP BY 时返回偶然选中的城市。"""
    group = tree.args.get("group")
    keys = group.expressions if group else []
    if any(not isinstance(item, exp.Column) or item.name == "outlet_id" for item in keys):
        raise UnsafeSQL("请按城市、品牌、国家、快照或能力标记分组，禁止按网点 ID 分组。")
    grouped = {key.name for key in keys}
    for expression in tree.expressions:
        for column in expression.find_all(exp.Column):
            if column.name not in grouped and not column.find_ancestor(exp.AggFunc):
                raise UnsafeSQL("非聚合输出列需要加入 GROUP BY。")


def validate_sql(sql, dialect="mysql"):
    """只执行白名单 AST 重建的 SQL，最多返回 50 行。"""
    tree = parse_one(sql)
    check_structure(tree)
    check_fields(tree)
    check_grouping(tree)
    limit = tree.args.get("limit")
    if limit:
        n = limit.expression
        if not isinstance(n, exp.Literal) or not n.is_int or not 1 <= int(n.this) <= 50:
            raise UnsafeSQL("LIMIT 必须是 1 至 50 的整数。")
    else:
        tree = tree.limit(50)
    try:
        return tree.sql(dialect=dialect, identify=True)
    except (SqlglotError, RecursionError, ValueError) as exc:
        raise UnsafeSQL("无法构建目标方言的 SQL。") from exc
