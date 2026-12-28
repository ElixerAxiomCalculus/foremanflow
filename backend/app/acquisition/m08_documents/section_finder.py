from __future__ import annotations

import re

import bm25s
import numpy as np

from app.contracts import DocumentLabel, Page, ParsedDocument, Record, Result, SectionMap, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.nlp.pdf_text import numbers_in

STATEMENTS = ("profit_and_loss", "balance_sheet", "cash_flow")


def scores_for(pages: list[Page], queries: list[str]) -> np.ndarray:
    """BM25 over headings and text; headings count three times."""
    corpus = [" ".join([*(p.headings * 3), p.text]) for p in pages]
    index = bm25s.BM25()
    index.index(bm25s.tokenize(corpus, show_progress=False), show_progress=False)
    total = np.zeros(len(pages))
    for query in queries:
        tokens = bm25s.tokenize(query, return_ids=False, show_progress=False)[0]
        if tokens:
            total = np.maximum(total, index.get_scores(tokens))
    return total


def locate_statements(pages: list[Page], table: dict[str, list[str]]) -> dict[str, tuple[int, float]]:
    """Best page of each statement: it names the statement near the top and is full of figures."""
    out = {}
    for name in STATEMENTS:
        ranked = scores_for(pages, table[name])
        for i, page in enumerate(pages):
            head = " ".join([*page.headings, page.text[:400]]).lower()
            titled = any(q in head for q in table[name])
            listed = bool(re.search(r"\b(contents|index)\b", head))
            ranked[i] *= (1.0 if titled else 0.0) * min(1.0, len(numbers_in(page.text)) / 15) * (0.1 if listed else 1.0)
        best = int(ranked.argmax()) if len(ranked) else 0
        if len(ranked) and ranked[best] > 0:
            out[name] = (pages[best].number, float(ranked[best]))
    return out


def locate_notes(pages: list[Page], table: dict[str, list[str]], statements: set[int]) -> list[int]:
    """Note pages come after the first statement and are not statements themselves."""
    after = min(statements, default=1)
    return [
        p.number
        for p in pages
        if p.number >= after
        and p.number not in statements
        and any(q in p.text.lower() for q in table["notes"])
        and len(numbers_in(p.text)) > 5
    ]


def locate_segments(pages: list[Page], table: dict[str, list[str]], name: str = "segment") -> list[int]:
    return [p.number for p in pages if any(q in p.text.lower() for q in table[name])]


def with_next(page: int, pages: list[Page]) -> list[int]:
    """A statement may run on to the next page."""
    following = next((p for p in pages if p.number == page + 1), None)
    runs_on = following and re.search(r"contd|continued", following.text[:300], re.IGNORECASE)
    return [page, page + 1] if runs_on else [page]


class SectionFinder(BaseAgent):
    manifest = manifest("M08.4", "Section Finder", "worker", "ParsedDocument DocumentLabel SectionMap", "SectionMap")
    sub_agents = {
        "Statement locator": locate_statements,
        "Notes locator": locate_notes,
        "Segment-note locator": locate_segments,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        reports = {d.document_id for d in ctx.read(DocumentLabel) if d.doc_type == "annual_report"}
        done = {s.document_id for s in ctx.read(SectionMap)}
        docs = [d for d in ctx.read(ParsedDocument) if d.document_id in reports - done]
        if not docs and not done:
            return Result.missing("annual reports")
        table = ctx.config.load("document_types")["sections"]
        out: list[Record] = []
        for doc in docs:
            found = locate_statements(doc.pages, table)
            sections = {name: with_next(page, doc.pages) for name, (page, _) in found.items()}
            taken = {p for found_pages in sections.values() for p in found_pages}
            sections["notes"] = locate_notes(doc.pages, table, taken)
            sections["segment"] = locate_segments(doc.pages, table)
            sections["related_party"] = locate_segments(doc.pages, table, "related_party")
            out.append(
                SectionMap(
                    document_id=doc.document_id,
                    firm_id=doc.firm_id,
                    sections=sections,
                    scores={n: s for n, (_, s) in found.items()},
                )
            )
        return Result.of(out)
