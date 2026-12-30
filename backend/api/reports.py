"""按登录身份读取报告，动态生成 Markdown 或无公式 Excel 文件。"""

import io

from fastapi import APIRouter, HTTPException, Response
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

from backend.api.auth import DB, Auth
from backend.database.connection import owned, require
from backend.database.models import Artifact, Entry

router = APIRouter()


def spreadsheet(table):
    """以字符类型写入文本，避免上传或模型生成的字符串成为可执行公式。"""
    if not table or not table.get("columns"):
        raise HTTPException(404, "无表格可导出")
    book = Workbook()
    sheet = book.active
    sheet.freeze_panes = "A2"
    for line in [table["columns"]] + table["rows"]:
        sheet.append([ILLEGAL_CHARACTERS_RE.sub("", v) if isinstance(v, str) else v for v in line])
        for cell in sheet[sheet.max_row]:
            if isinstance(cell.value, str):
                cell.data_type = "s"
    data = io.BytesIO()
    book.save(data)
    return Response(
        data.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=dealer-atlas.xlsx"},
    )


def markdown(result):
    """报告含快照日、数据边界和可核对的表格。"""
    table = result["table"]
    rows = [table["columns"], ["---"] * len(table["columns"]), *table["rows"]]
    lines = ["# 渠道布局报告", "", result["answer"], "", "合成快照，仅用于功能验证。", ""]
    for row in rows:
        lines.append("| " + " | ".join(str(v) if v is not None else "无分母" for v in row) + " |")
    return "\n".join(lines)


@router.get("/reports")
def reports(user=Auth, db=DB):
    """按时间列出本人的报告。"""
    rows = db.scalars(owned(Artifact, user).order_by(Artifact.created_at.desc()))
    return [
        dict(
            id=r.id,
            title=r.title,
            created_at=r.created_at.isoformat() + "Z",
            conversation_id=r.conversation_id,
        )
        for r in rows
    ]


@router.get("/reports/{key}.md")
def download(key: str, user=Auth, db=DB):
    """下载已保存的报告。"""
    item = require(db, Artifact, user, key)
    return Response(
        item.text,
        media_type="text/markdown",
        headers={"Content-Disposition": "attachment; filename=report.md"},
    )


@router.get("/reports/{key}.xlsx")
def export_report(key: str, user=Auth, db=DB):
    """仅导出本次报告中的聚合值。"""
    return spreadsheet(require(db, Artifact, user, key).data)


@router.get("/messages/{mid}/export.xlsx")
def export_message(mid: str, user=Auth, db=DB):
    """下载一轮查询的结果表。"""
    item = require(db, Entry, user, mid)
    return spreadsheet((item.result or {}).get("table"))
