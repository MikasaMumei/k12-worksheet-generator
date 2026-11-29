from __future__ import annotations

import os
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont, TTFError
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..schemas import Lesson
from .layout import lesson_blocks
from .math import RichMathLine, has_math

FONT_NAME = "WorksheetCJK"
FONT_PATHS = (
    Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"),
    Path("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"),
    Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "msyh.ttc",
)


class WorksheetFontError(RuntimeError):
    pass


def _register_fonts() -> None:
    try:
        pdfmetrics.getFont(FONT_NAME)
    except KeyError:
        configured = os.environ.get("WORKSHEET_PDF_FONT")
        candidates = (Path(configured).expanduser(),) if configured else FONT_PATHS
        for path in candidates:
            if not path.is_file():
                continue
            try:
                pdfmetrics.registerFont(TTFont(FONT_NAME, str(path)))
                return
            except (TTFError, OSError) as error:
                if configured:
                    raise WorksheetFontError("WORKSHEET_PDF_FONT 必须指向可用的中文 TrueType 字体") from error
        raise WorksheetFontError("找不到中文 TrueType 字体，请用 WORKSHEET_PDF_FONT 指定 .ttf 或 TrueType .ttc")


def _p(text, style):
    if has_math(text):
        result = RichMathLine(text, font_name=FONT_NAME, font_size=style.fontSize,
                              color=style.textColor, indent=style.leftIndent)
        result.keepWithNext = getattr(style, "keepWithNext", False)
        result.spaceBefore, result.spaceAfter = style.spaceBefore, style.spaceAfter
        return result
    return Paragraph(escape(text).replace("\n", "<br/>"), style)


def render_pdf(
    lesson: Lesson, output_path: Path, *, teacher: bool,
    figure_paths: dict[str, Path] | None = None, figure_path: Path | None = None,
) -> Path:
    _register_fonts()
    body = ParagraphStyle("body", fontName=FONT_NAME, fontSize=10.5 if teacher else 11, leading=15.5,
                          wordWrap="CJK", spaceAfter=3, textColor=colors.black)
    styles = {
        "paragraph": body,
        "title": ParagraphStyle("title", parent=body, fontSize=18, leading=23,
                                alignment=TA_CENTER, spaceAfter=6, keepWithNext=True),
        "heading": ParagraphStyle("heading", parent=body, fontSize=12, leading=18,
                                  spaceBefore=9, spaceAfter=5, keepWithNext=True),
        "meta": ParagraphStyle("meta", parent=body, fontSize=9, leading=13, alignment=TA_CENTER),
        "note": ParagraphStyle("note", parent=body, fontSize=9, leading=14),
        "question": ParagraphStyle("question", parent=body, spaceBefore=5, keepWithNext=True),
        "method": ParagraphStyle("method", parent=body, keepWithNext=True),
        "answer": ParagraphStyle("answer", parent=body, leftIndent=10, spaceAfter=3),
    }
    story = []
    blocks = lesson_blocks(lesson, teacher=teacher)
    for index, block in enumerate(blocks):
        kind, text = block["kind"], block["text"]
        if kind == "space":
            story.append(Spacer(1, max(1, block["height"]) * mm))
        elif kind == "figure":
            path = (figure_paths or {}).get(block["item_id"])
            if path:
                story.append(Image(str(path), width=85*mm, height=60*mm, hAlign="LEFT"))
                if text:
                    story.append(_p(text, styles["note"]))
        elif kind == "table":
            rows = block["rows"]
            table = Table([[_p(str(c), body) for c in row] for row in rows],
                          colWidths=[172*mm/len(rows[0])]*len(rows[0]), hAlign="LEFT")
            table.setStyle(TableStyle([
                ("GRID", (0, 0), (-1, -1), .4, colors.grey),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]))
            story.append(table)
        else:
            paragraph = _p(text, styles[kind])
            if kind == "answer" and index+1 < len(blocks) and blocks[index+1]["kind"] == "note":
                paragraph.keepWithNext = True
            story.append(paragraph)

    def header(canvas, document):
        canvas.saveState()
        canvas.setFont(FONT_NAME, 8)
        canvas.drawRightString(A4[0]-19*mm, A4[1]-10*mm, f"数学讲义 · r{lesson.revision}")
        canvas.drawCentredString(A4[0]/2, 9*mm, str(document.page))
        canvas.restoreState()

    output_path.parent.mkdir(parents=True, exist_ok=True)
    document = SimpleDocTemplate(str(output_path), pagesize=A4, leftMargin=19*mm, rightMargin=19*mm,
                                 topMargin=18*mm, bottomMargin=17*mm, title=lesson.title)
    document.build(story, onFirstPage=header, onLaterPages=header)
    return output_path
