from __future__ import annotations

import io
import re

import pdfplumber
from pdfplumber.page import Page as PlumberPage

from app.contracts import Cell, Page, Table


def headings_of(page: PlumberPage) -> list[str]:
    """Lines printed larger than the body, or short lines in capitals."""
    lines = page.extract_text_lines(return_chars=True)
    if not lines:
        return []
    sizes = [line["chars"][0]["size"] for line in lines]
    body = sorted(sizes)[len(sizes) // 2]
    return [
        line["text"].strip()
        for line, size in zip(lines, sizes, strict=True)
        if len(line["text"]) < 120 and (size > body * 1.15 or (line["text"].isupper() and len(line["text"]) > 5))
    ]


def read_pages(data: bytes) -> list[Page]:
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return [
            Page(number=n, text=page.extract_text() or "", headings=headings_of(page))
            for n, page in enumerate(pdf.pages, start=1)
        ]


def read_tables(data: bytes, pages: list[int]) -> list[Table]:
    """Tables drawn with ruling lines; other pages are read line by line later."""
    out: list[Table] = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for number in pages:
            page = pdf.pages[number - 1]
            for index, table in enumerate(page.find_tables()):
                rows = [
                    [
                        Cell(text=re.sub(r"\s+", " ", text or "").strip(), box=tuple(box) if box else None)
                        for text, box in zip(texts, row.cells, strict=True)
                    ]
                    for texts, row in zip(table.extract(), table.rows, strict=True)
                ]
                above = page.crop((0, max(0, table.bbox[1] - 60), page.width, max(1, table.bbox[1])))
                caption = above.extract_text() or "" if table.bbox[1] > 2 else ""
                out.append(Table(page=number, index=index, caption=caption, box=tuple(table.bbox), rows=rows))
    return out


def numbers_in(text: str) -> set[str]:
    """Printed figures of three or more digits, for cross-checks."""
    return {n.replace(",", "") for n in re.findall(r"\d[\d,]*\.?\d*", text) if len(re.sub(r"\D", "", n)) >= 3}
