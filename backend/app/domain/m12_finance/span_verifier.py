from __future__ import annotations

import asyncio
import io
import re
from decimal import Decimal

import pdfplumber

from app.contracts import Observation, ParsedDocument, Problem, QualityFlag, RawDocument, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.nlp.quantities import NUMBER, parse_number, unit_in_header
from app.repository.vault import read_raw

Box = tuple[float, float, float, float]


def squeeze(text: str) -> str:
    return re.sub(r"\s+", "", text).lower()


def quote_on_page(quote: str, page_text: str) -> bool:
    """Every word is on the page, and every number stands there as a whole."""
    page, tokens = squeeze(page_text), set(page_text.split())
    return bool(quote.strip()) and all(
        word in tokens if re.search(r"\d", word) else squeeze(word) in page for word in quote.split()
    )


def number_in_quote(value: Decimal, quote: str) -> bool:
    return any(parse_number(n) == value for n in re.findall(NUMBER, quote))


def unit_printed(unit: str, text: str) -> bool:
    """The page header states the stored scale."""
    found = unit_in_header(text, unit.split(" ")[0])
    return found == unit


def box_value(pdf: bytes, cells: list[tuple[int, Box]]) -> list[Decimal | None]:
    """Read the printed cells again, straight from the original file."""
    out = []
    with pdfplumber.open(io.BytesIO(pdf)) as document:
        for number, box in cells:
            page = document.pages[number - 1]
            x0, top, x1, bottom = page.bbox
            grown = (max(x0, box[0] - 2), max(top, box[1] - 2), min(x1, box[2] + 2), min(bottom, box[3] + 2))
            out.append(parse_number(page.crop(grown).extract_text() or ""))
    return out


def page_number(row: Observation) -> int:
    found = re.search(r"\d+", row.provenance.locator or "")
    return int(found[0]) if found else 0


class SpanVerifier(BaseAgent):
    manifest = manifest(
        "M12.5",
        "Span Verifier",
        "worker",
        "Observation RawDocument ParsedDocument",
        "Observation QualityFlag",
        timeout_s=1800,
    )
    sub_agents = {
        "Quote is on the page": quote_on_page,
        "Number is in the quote": number_in_quote,
        "Unit is in the header": unit_printed,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        raw = [o for o in ctx.read(Observation) if o.stage == "raw"]
        files = {f.id: f for f in ctx.read(RawDocument)}
        docs = {d.document_id: d for d in ctx.read(ParsedDocument)}
        out: list[Record] = []
        failed = 0
        for document_id in sorted({o.provenance.document_id or "" for o in raw}):
            rows = [o for o in raw if (o.provenance.document_id or "") == document_id]
            file, doc = files.get(document_id), docs.get(document_id)
            boxed = [
                o
                for o in rows
                if o.provenance.box and file and file.mime == "application/pdf" and "scan" not in o.flags
            ]
            seen: dict[str, Decimal | None] = {}
            if file and boxed:
                cells = [(page_number(o), o.provenance.box) for o in boxed if o.provenance.box]
                values = await asyncio.to_thread(box_value, read_raw(ctx.settings, file.sha256), cells)
                seen = {o.id: v for o, v in zip(boxed, values, strict=True)}
            for row in rows:
                reason = self._fault(row, file, doc, seen)
                if reason is None:
                    out.append(row.revise(stage="verified"))
                    continue
                failed += 1
                out.append(
                    QualityFlag(
                        firm_id=row.firm_id,
                        fiscal_year=row.fiscal_year,
                        variable=row.variable,
                        check="span",
                        severity="warn",
                        message=f"Rejected: {reason}",
                        observation_id=row.id,
                    )
                )
        problems = [Problem(code="span", message=f"{failed} values were not found at their source")] if failed else []
        return Result.of(out, problems)

    def _fault(
        self, row: Observation, file: RawDocument | None, doc: ParsedDocument | None, seen: dict[str, Decimal | None]
    ) -> str | None:
        quote = row.provenance.quote or ""
        if file is None:
            return "the source file is missing"
        if not number_in_quote(row.value, quote):
            return "the number is not in the quoted text"
        if row.provenance.method == "api":
            return None
        page = next((p for p in doc.pages if p.number == page_number(row)), None) if doc else None
        if page is None or not quote_on_page(quote, page.text):
            return "the quote is not on the page"
        if not unit_printed(row.unit, page.text):
            return "the unit is not in the header"
        if row.id in seen and seen[row.id] != row.value:
            return "the printed cell holds another number"
        return None
