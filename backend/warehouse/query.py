"""查询契约、授权与筛选范围。仅仓库构造 Scope SQL，工具和模型不能设置认证信息。"""
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Action = Literal["count", "list", "compare", "coverage", "top", "both", "gap", "rate", "trend", "analysis"]


class Scope(BaseModel):
    """由当前登录人的权限计算得出，空列表表示无权访问。"""

    model_config = ConfigDict(extra="forbid", coerce_numbers_to_str=True)
    tenant_id: str = Field(min_length=1)
    countries: list[str]
    brands: list[str]


class Query(BaseModel):
    """动作决定走标准工具或动态分析，as_of 可选择历史快照。"""

    model_config = ConfigDict(extra="forbid")
    action: Action
    country_code: str | None = None
    countries: list[str] | None = Field(default=None, max_length=10)
    brands: list[str] | None = Field(default=None, max_length=10)
    city: str | None = Field(default=None, max_length=80)
    outlet_type: Literal["sales", "service"] | None = None
    group_by_city: bool = False
    limit: int = Field(default=5, ge=1, le=50)
    months: int = Field(default=1, ge=1, le=12)
    as_of: str | None = None

    @field_validator("as_of")
    @classmethod
    def check_date(cls, value):
        """只接受明确快照日期。"""
        return date.fromisoformat(value).isoformat() if value else None


class InvalidScope(ValueError):
    """将越权、未覆盖、需要补充信息三类业务结果交给前端。"""

    def __init__(self, status, message):
        """保留可公开的状态名和解释。"""
        self.status = status
        super().__init__(message)


def periods(query, dates):
    """按月返回以指定快照为末期的时间范围，拒绝编造缺失月份。"""
    end = query.as_of or dates[-1]
    if end not in dates:
        raise InvalidScope("uncovered", "当前没有该日期的数据快照。")
    pos = dates.index(end) + 1
    number = query.months
    if number > pos:
        raise InvalidScope("uncovered", "历史快照不足，无法满足指定月份数。")
    if number > 1 and query.action not in {"analysis", "trend"}:
        raise InvalidScope("clarification", "多月问题请指定逐月趋势或使用分析查询。")
    return dates[pos-number:pos]


def allowed(query, scope, coverage):
    """先核查授权再检查数据缺失，单国和多国输入均不能扩大调用者权限。"""
    countries = query.countries or ([query.country_code] if query.country_code else [])
    if query.country_code and query.country_code not in countries:
        raise InvalidScope("clarification", "国家条件不一致，请重新指定市场。")
    if not countries and query.action == "coverage":
        countries = sorted(set(scope.countries) & set(coverage))
    if not countries:
        raise InvalidScope("clarification", "请指定要查询的国家。")
    if not set(countries) <= set(scope.countries) or not set(query.brands or []) <= set(scope.brands):
        raise InvalidScope("forbidden", "请求的市场或品牌不在授权范围内。")
    brands = list(dict.fromkeys(query.brands or scope.brands))
    if not brands:
        raise InvalidScope("forbidden", "未授予品牌访问权限。")
    for country in countries:
        if query.brands and not set(brands) <= coverage.get(country, set()):
            raise InvalidScope("uncovered", "当前快照未覆盖指定的市场或品牌，无法判断数量。")
        if not coverage.get(country, set()).intersection(brands):
            raise InvalidScope("uncovered", "当前快照无可用的授权样本。")
    if query.action == "compare" and len(set(query.brands or [])) < 2:
        raise InvalidScope("clarification", "请提供需要比较的至少两个品牌。")
    if query.action in {"gap", "both"} and len(set(query.brands or [])) != 2:
        raise InvalidScope("clarification", "请提供恰好两个品牌。")
    return countries, brands


def parameters(query, scope, dates, coverage):
    """逐期验证完整性，返回只用于 SQLAlchemy 绑定的普通值。"""
    months = periods(query, dates)
    for period in months:
        countries, brands = allowed(query, scope, coverage[period])
    kind = None if query.action == "rate" else query.outlet_type
    return {"dates": months, "countries": countries, "brands": brands, "city": query.city, "kind": kind}


def scope_sql(params, details=False):
    """构造带授权条件的 CTE。仅明细工具可读名称与地址，自主分析从未获得这些列。"""
    columns = "d.as_of, d.country_code, d.brand, d.city, d.outlet_id, d.has_sales, d.has_service"
    if details:
        columns += ", d.name, d.address"
    filters = ["d.as_of IN :dates", "d.country_code IN :countries", "d.brand IN :brands"]
    if params["city"]:
        filters.append("d.city = :city")
    if params["kind"]:
        filters.append("d.has_sales = 1" if params["kind"] == "sales" else "d.has_service = 1")
    return f"""WITH scoped_outlets AS (
    SELECT {columns}
    FROM dealer_outlets_view d JOIN data_coverage c
      ON c.snapshot_id=d.snapshot_id AND c.brand=d.brand AND c.country_code=d.country_code
    WHERE {" AND ".join(filters)}
)
"""
