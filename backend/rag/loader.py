"""从字节流读取文档并按章节切块。由 Knowledge.put 调用，不将上传文件写入磁盘。"""
import re
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

MAX_BYTES = 4 * 1024 * 1024
MAX_CHARS = 150_000


def _read_pdf(stream):
    """按页提取可复制文字，保留原页码以便回查。"""
    from pypdf import PdfReader

    reader = PdfReader(stream)
    if len(reader.pages) > 160:
        raise ValueError("PDF 超过 160 页")
    for i, page in enumerate(reader.pages, start=1):
        yield f"第 {i} 页", page.extract_text() or ""


def _read_docx(stream):
    """保留正文与简单表格的块顺序，忽略嵌入对象。"""
    from docx import Document
    from docx.text.paragraph import Paragraph

    doc = Document(stream)
    heading, lines = "正文", []
    for block in doc.iter_inner_content():
        if isinstance(block, Paragraph):
            if block.style and block.style.name.startswith("Heading"):
                yield heading, "\n".join(lines)
                heading, lines = block.text, []
            else:
                lines.append(block.text)
        else:
            lines.extend(" | ".join(c.text for c in row.cells) for row in block.rows)
    yield heading, "\n".join(lines)


def _read_xlsx(stream):
    """只读可见表中的缓存值，不运行公式或访问外部链接。"""
    from openpyxl import load_workbook

    book = load_workbook(stream, read_only=True, data_only=True, keep_links=False)
    try:
        for sheet in book:
            if sheet.sheet_state != "visible":
                continue
            if (sheet.max_row or 0) > 5000 or (sheet.max_column or 0) > 80:
                raise ValueError("工作表超过 5000 行或 80 列")
            rows = sheet.iter_rows(values_only=True, max_row=5000, max_col=80)
            lines = (" | ".join("" if x is None else str(x) for x in row).rstrip(" |") for row in rows)
            yield sheet.title, "\n".join(line for line in lines if line)
    finally:
        book.close()


def _sections(name, data, kind):
    """按扩展名分派读取器。仅内部元数据、SQL 和记忆可直接用标题与字符串。"""
    if kind != "knowledge" and isinstance(data, str):
        yield name, data
        return
    suffix = Path(name).suffix.lower()
    stream = BytesIO(data.encode() if isinstance(data, str) else data)
    if stream.getbuffer().nbytes > MAX_BYTES:
        raise ValueError("单份知识文档不得超过 4 MiB")
    if suffix in (".md", ".txt"):
        content = stream.getvalue().decode("utf-8-sig")
        parts = re.split(r"^#{1,4}[ \t]+(.+)$", content, flags=re.MULTILINE) if suffix == ".md" else [content]
        yield "正文", parts[0]
        yield from zip(parts[1::2], parts[2::2])
    elif suffix in (".docx", ".xlsx"):
        with ZipFile(stream) as archive:
            if sum(i.file_size for i in archive.infolist()) > 32 * 1024 * 1024:
                raise ValueError("解压后的文档过大")
        stream.seek(0)
        yield from (_read_docx(stream) if suffix == ".docx" else _read_xlsx(stream))
    elif suffix == ".pdf":
        yield from _read_pdf(stream)
    else:
        raise ValueError("支持 UTF-8 的 md、txt 及 pdf、docx、xlsx")


def chunks(name, data, kind, size=400, overlap=60):
    """按自然章节切分，再做字符滑窗。返回原文和章节、偏移等定位信息。"""
    result, total = [], 0
    try:
        for number, (title, body) in enumerate(_sections(name, data, kind), 1):
            total += len(title) + len(body)
            if total > MAX_CHARS or number > 2000:
                raise ValueError("文档过长，请拆分为更小的章节")
            body = body.strip()
            for offset in range(0, len(body), size - overlap):
                result.append({"section": title.strip()[:240], "text": body[offset:offset + size],
                                   "number": number, "offset": offset})
                if offset + size >= len(body):
                    break
    except ValueError:
        raise
    except Exception as error:
        raise ValueError("无法读取文档，请检查文件类型、编码或加密状态") from error
    if not result:
        raise ValueError("没有可检索文字。扫描件请先完成 OCR。")
    return result
