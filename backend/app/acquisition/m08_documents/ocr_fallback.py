from __future__ import annotations

import asyncio
import threading
from typing import Any

import numpy as np

from app.contracts import Page, ParsedDocument, Problem, RawDocument, Record, Result, ReviewItem, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.repository.vault import read_raw

_lock = threading.Lock()
_engine: Any = None


def is_scan(page: Page, floor: int) -> bool:
    return not page.ocr and len(page.text.strip()) < floor


def read_scan(data: bytes, number: int) -> tuple[str, list[float]]:
    """Render one page and read it."""
    global _engine
    import pypdfium2 as pdfium
    from rapidocr import RapidOCR

    with _lock:
        if _engine is None:
            _engine = RapidOCR()
        document = pdfium.PdfDocument(data)
        try:
            image = document[number - 1].render(scale=2).to_numpy()
        finally:
            document.close()
        found = _engine(image)
    if found.txts is None:
        return "", []
    return "\n".join(found.txts), [float(s) for s in found.scores]


def quality(scores: list[float]) -> float:
    return round(float(np.mean(scores)), 3) if scores else 0.0


class OcrFallback(BaseAgent):
    manifest = manifest(
        "M08.3",
        "OCR Fallback",
        "small_model",
        "RawDocument ParsedDocument",
        "ParsedDocument ReviewItem",
        "small",
        timeout_s=3600,
    )
    sub_agents = {"Scan detector": is_scan, "OCR engine": read_scan, "Quality score": quality}

    async def run(self, task: Task, ctx: Context) -> Result:
        parsed = ctx.read(ParsedDocument)
        if not parsed:
            return Result.missing("parsed documents")
        table = ctx.config.load("thresholds")["documents"]
        files = {f.id: f for f in ctx.read(RawDocument)}
        out: list[Record] = []
        problems = []
        for doc in parsed:
            file = files.get(doc.document_id)
            scans = [p.number for p in doc.pages if is_scan(p, table["min_chars_per_page"])]
            if file is None or file.mime != "application/pdf" or not scans:
                continue
            data = read_raw(ctx.settings, file.sha256)
            pages = []
            for page in doc.pages:
                if page.number not in scans:
                    pages.append(page)
                    continue
                try:
                    text, scores = await asyncio.to_thread(read_scan, data, page.number)
                except Exception as error:
                    problems.append(
                        Problem(code="ocr", message=type(error).__name__, subject=f"{file.id} p{page.number}")
                    )
                    pages.append(page)
                    continue
                score = quality(scores)
                pages.append(Page(number=page.number, text=text or page.text, ocr=True, quality=score))
                if text and score < table["ocr_quality"]:
                    out.append(
                        ReviewItem(
                            kind="scan",
                            subject=f"{file.id} page {page.number}",
                            raised_by="M08.3",
                            question="This scan is hard to read. Please check the page.",
                            payload={"quality": score},
                        )
                    )
            if pages != doc.pages:
                out.append(doc.revise(pages=pages))
        return Result.of(out, problems)
