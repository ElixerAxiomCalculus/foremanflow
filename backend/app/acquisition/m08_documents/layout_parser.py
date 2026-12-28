from __future__ import annotations

import asyncio
import io
import re
from pathlib import Path
from typing import Any

import pandas as pd
import trafilatura

from app.contracts import Cell, Page, ParsedDocument, Problem, RawDocument, Record, Result, Table, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.nlp.docling_reader import read_layout, release
from app.nlp.pdf_text import numbers_in, read_pages, read_tables
from app.repository.vault import read_raw

READABLE = {"annual_report", "investor_presentation", "datasheet", "news", "market_report", "company_page", "unknown"}


def text_and_headings(data: bytes, mime: str) -> list[Page]:
    """Page text; an HTML or text file counts as one page."""
    if mime == "application/pdf":
        return read_pages(data)
    text = data.decode("utf-8", errors="replace")
    if "html" in mime:
        titles = [re.sub(r"<[^>]+>", "", t).strip() for t in re.findall(r"<h[1-3][^>]*>(.*?)</h[1-3]>", text, re.S)]
        body = trafilatura.extract(text, include_tables=False, favor_recall=True) or ""
        return [Page(number=1, text=body, headings=titles)]
    return [Page(number=1, text=text)]


def table_pages(pages: list[Page], sections: dict[str, list[str]], limit: int) -> list[int]:
    """All pages of a short file; in a long one, only pages that name a statement or note."""
    if len(pages) <= limit:
        return [p.number for p in pages]
    words = [w for group in sections.values() for w in group]
    hits = [p.number for p in pages if any(w in p.text.lower() for w in words) and len(numbers_in(p.text)) > 15]
    near = {n + d for n in hits for d in (0, 1)}
    return sorted(n for n in near if n <= len(pages))


def tables_with_cells(
    data: bytes, mime: str, pages: list[int], models: Path | None
) -> tuple[list[Table], dict[int, list[str]]]:
    if mime == "application/pdf":
        return read_layout(data, pages, models) if models else (read_tables(data, pages), {})
    if "html" not in mime:
        return [], {}
    try:
        # Without a named parser, a page with no table asks for one that is not installed.
        frames = pd.read_html(io.StringIO(data.decode("utf-8", errors="replace")), flavor="lxml", keep_default_na=False)
    except ValueError:
        return [], {}
    out = []
    for index, frame in enumerate(frames):
        head = (
            [[Cell(text=str(c)) for c in frame.columns]] if not all(isinstance(c, int) for c in frame.columns) else []
        )
        rows = head + [[Cell(text=str(v)) for v in row] for row in frame.astype(str).to_numpy()]
        out.append(Table(page=1, index=index, rows=rows))
    return out, {}


def page_and_box(tables: list[Table], pages: list[Page]) -> list[str]:
    """Figures in a table that its own page text does not show."""
    text = {p.number: numbers_in(p.text) for p in pages}
    notes = []
    for table in tables:
        cells = numbers_in(" ".join(c.text for row in table.rows for c in row))
        lost = cells - text.get(table.page, set())
        if cells and len(lost) / len(cells) > 0.1:
            notes.append(f"page {table.page} table {table.index}: {len(lost)} figures differ from the page text")
    return notes


def parse(data: bytes, mime: str, limit: int, sections: dict[str, list[str]], models: Path | None) -> dict[str, Any]:
    pages = text_and_headings(data, mime)
    wanted = table_pages(pages, sections, limit)
    checks: list[str] = []
    parser = "docling" if models else "pdfplumber"
    try:
        tables, headings = tables_with_cells(data, mime, wanted, models)
    except Exception as error:
        # A layout failure falls back to the simpler parser and is noted.
        checks.append(f"docling failed: {type(error).__name__}")
        parser = "pdfplumber"
        tables, headings = tables_with_cells(data, mime, wanted, None)
    for page in pages:
        page.headings = headings.get(page.number) or page.headings
    checks += page_and_box(tables, pages)
    return {
        "pages": pages,
        "tables": tables,
        "parser": parser if mime == "application/pdf" else "html",
        "checks": checks,
    }


class LayoutParser(BaseAgent):
    manifest = manifest(
        "M08.2", "Layout Parser", "small_model", "RawDocument ParsedDocument", "ParsedDocument", "small", timeout_s=3600
    )
    sub_agents = {
        "Text and headings": text_and_headings,
        "Tables with cells": tables_with_cells,
        "Page and box location": page_and_box,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        done = {p.document_id for p in ctx.read(ParsedDocument)}
        files = [f for f in ctx.read(RawDocument) if f.doc_type in READABLE and f.id not in done]
        if not files and not done:
            return Result.missing("documents to read")
        limit = ctx.config.load("thresholds")["documents"]["full_layout_pages"]
        folder = ctx.settings.resolve(ctx.settings.hf_home) / "docling"
        models = folder if ctx.settings.small_models_enabled and folder.exists() else None
        sections = ctx.config.load("document_types")["sections"]
        out: list[Record] = []
        problems = []
        for file in files:
            data = read_raw(ctx.settings, file.sha256)
            try:
                parts = await asyncio.to_thread(parse, data, file.mime, limit, sections, models)
            except Exception as error:
                problems.append(Problem(code="unreadable", message=f"{type(error).__name__}", subject=file.id))
                continue
            out.append(ParsedDocument(document_id=file.id, firm_id=file.firm_id, **parts))
        if files and models:
            await asyncio.to_thread(release)
        return Result.of(out, problems)
