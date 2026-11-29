from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Mm, Pt, RGBColor

from ..schemas import Lesson
from .layout import lesson_blocks
from .math import append_rich_paragraph


def render_docx(
    lesson: Lesson, output_path: Path, *, teacher: bool,
    figure_paths: dict[str, Path] | None = None, figure_path: Path | None = None,
) -> Path:
    document = Document()
    section = document.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.top_margin, section.bottom_margin = Cm(1.8), Cm(1.7)
    section.left_margin, section.right_margin = Cm(1.9), Cm(1.9)
    section.header_distance, section.footer_distance = Cm(.7), Cm(.7)
    for name, size in [("Normal", 11), ("Title", 18), ("Heading 1", 12)]:
        style = document.styles[name]
        style.font.name, style.font.size = "Arial Unicode MS", Pt(size)
        style.font.color.rgb = RGBColor(20, 20, 20)
        for key in ["ascii", "hAnsi", "eastAsia"]:
            style._element.get_or_add_rPr().rFonts.set(qn(f"w:{key}"), "Arial Unicode MS")
        style.paragraph_format.space_after = Pt(4)
        style.paragraph_format.line_spacing = 1.12
    document.styles["Heading 1"].paragraph_format.space_before = Pt(10)
    header = section.header.paragraphs[0]
    header.text = f"数学讲义 · r{lesson.revision}"
    header.runs[0].font.size = Pt(8)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    footer._p.append(field)
    for block in lesson_blocks(lesson, teacher=teacher):
        kind, text = block["kind"], block["text"]
        if kind == "table":
            rows = block["rows"]
            table = document.add_table(rows=len(rows), cols=len(rows[0]))
            table.style = "Table Grid"
            for row, values in zip(table.rows, rows, strict=True):
                for cell, value in zip(row.cells, values, strict=True):
                    append_rich_paragraph(cell.paragraphs[0], str(value))
            continue
        if kind == "space":
            if block["height"] > 0:
                paragraph = document.add_paragraph()
                paragraph.paragraph_format.line_spacing = Mm(block["height"])
                paragraph.paragraph_format.space_after = Pt(0)
                paragraph.add_run(" ").font.size = Pt(1)
            continue
        if kind == "figure":
            path = (figure_paths or {}).get(block["item_id"])
            if path:
                document.add_picture(str(path), width=Cm(8.5))
                if text:
                    append_rich_paragraph(document.add_paragraph(), text)
            continue
        style = {"title": "Title", "heading": "Heading 1"}.get(kind, "Normal")
        paragraph = document.add_paragraph(style=style)
        append_rich_paragraph(paragraph, text)
        if kind == "title":
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if kind in {"question", "method"}:
            paragraph.paragraph_format.keep_with_next = True
        if kind in {"meta", "note"}:
            for run in paragraph.runs:
                run.font.size = Pt(9)
        if kind == "answer":
            paragraph.paragraph_format.left_indent = Cm(.35)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    document.save(output_path)
    return output_path
