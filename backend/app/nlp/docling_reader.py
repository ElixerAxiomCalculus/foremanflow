from __future__ import annotations

import gc
import io
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from app.contracts import Cell, Table

# One thread for all layout work, because torch keeps memory for every thread that calls it.
_thread = ThreadPoolExecutor(1, thread_name_prefix="layout")
_converter: Any = None


def converter(models: Path) -> Any:
    """One shared converter; its models load on first use."""
    global _converter
    if _converter is None:
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        from docling.document_converter import DocumentConverter, PdfFormatOption

        options = PdfPipelineOptions(
            artifacts_path=models, do_ocr=False, do_table_structure=True, enable_remote_services=False
        )
        _converter = DocumentConverter(
            allowed_formats=[InputFormat.PDF],
            format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)},
        )
    return _converter


def release() -> None:
    """Give the memory of the layout models back."""
    _thread.submit(_drop).result()


def _drop() -> None:
    global _converter
    _converter = None
    gc.collect()


def runs_of(pages: list[int]) -> list[tuple[int, int]]:
    """Consecutive page numbers joined into ranges."""
    out: list[tuple[int, int]] = []
    for page in sorted(set(pages)):
        if out and page == out[-1][1] + 1:
            out[-1] = (out[-1][0], page)
        else:
            out.append((page, page))
    return out


def top_left(box: Any, height: float) -> tuple[float, float, float, float]:
    b = box.to_top_left_origin(height)
    return (float(b.l), float(b.t), float(b.r), float(b.b))


def read_layout(data: bytes, pages: list[int], models: Path) -> tuple[list[Table], dict[int, list[str]]]:
    """Tables with page and box, and headings by page."""
    return _thread.submit(_read, data, pages, models).result()


def _read(data: bytes, pages: list[int], models: Path) -> tuple[list[Table], dict[int, list[str]]]:
    from docling.datamodel.base_models import DocumentStream

    tables: list[Table] = []
    headings: dict[int, list[str]] = {}
    for first, last in runs_of(pages):
        stream = DocumentStream(name="document.pdf", stream=io.BytesIO(data))
        doc = converter(models).convert(stream, page_range=(first, last)).document
        for item in doc.texts:
            if str(item.label) in ("section_header", "title") and item.prov:
                headings.setdefault(item.prov[0].page_no, []).append(item.text)
        for index, table in enumerate(doc.tables):
            if not table.prov:
                continue
            number = table.prov[0].page_no
            height = doc.pages[number].size.height
            rows = [
                [Cell(text=c.text.strip(), box=top_left(c.bbox, height) if c.bbox else None) for c in row]
                for row in table.data.grid
            ]
            caption = table.caption_text(doc) or " ".join(headings.get(number, [])[-2:])
            tables.append(
                Table(page=number, index=index, caption=caption, box=top_left(table.prov[0].bbox, height), rows=rows)
            )
    return tables, headings
