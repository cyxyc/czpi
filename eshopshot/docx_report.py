"""Builds the final .docx: the screenshots of one page stacked under each other, in scroll order."""
from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Pt

MARGIN_CM = 1.5
PAGE_WIDTH_CM = 21.0


def build_docx(path: Path, url: str, title: str, taken_at: str, images: list[Path], note: str = "") -> Path:
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(PAGE_WIDTH_CM), Cm(29.7)
    section.left_margin = section.right_margin = Cm(MARGIN_CM)
    section.top_margin = section.bottom_margin = Cm(MARGIN_CM)

    doc.add_heading(title or url, level=1)
    info = doc.add_paragraph()
    info.add_run(f"URL: {url}\nDatum a čas: {taken_at}\nPočet snímků: {len(images)}")
    if note:
        warn = info.add_run(f"\n{note}")
        warn.bold = True

    width = Cm(PAGE_WIDTH_CM - 2 * MARGIN_CM)
    for image in images:
        par = doc.add_paragraph()
        par.alignment = WD_ALIGN_PARAGRAPH.CENTER
        par.paragraph_format.space_after = Pt(6)
        par.add_run().add_picture(str(image), width=width)
    doc.save(str(path))
    return path
