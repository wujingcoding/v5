"""明确请求历史时，从当前用户的运行记录与向量记忆中召回。由 LangGraph 记忆节点调用。"""

from backend.database.connection import owned
from backend.database.models import Run


def personal_context(ctx, question):
    """只针对本人、跨会话取最近的五个问题，结果直接显示给用户。"""
    if any(word in question for word in ("上次", "之前", "历史提问")):
        with ctx.app.db() as db:
            recent = owned(Run, ctx.user).where(Run.id != ctx.run_id, Run.status == "ok")
            records = db.scalars(recent.order_by(Run.created_at.desc()).limit(5))
            text = "\n".join(f"{record.created_at:%Y-%m-%d}  {record.question}" for record in records)
        return text or "暂时没有已完成的历史提问。", []
    if "偏好" in question:
        prefs = ctx.user.preferences
        brands = "、".join(prefs["brands"]) or "全部获准品牌"
        return f"默认品牌为{brands}，图表设置为 {prefs['chart']}。", []
    hits = ctx.app.rag.search(question, kind="memory", **ctx.index_scope)
    return "\n".join(hit["text"] for hit in hits) or "暂时没有匹配的个人记忆。", hits
