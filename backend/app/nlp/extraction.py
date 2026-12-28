from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np

from app.contracts import DocumentLabel, Observation, ParsedDocument, Provenance, RawDocument, ReviewItem, SourceTier
from app.core.context import Context
from app.core.errors import Unavailable
from app.nlp.periods import label_of
from app.nlp.statements import Match, Reading, read_table, table_from_text
from app.nlp.thresholds import Band, band


def meaning_scorer(ctx: Context) -> Callable[[list[str], list[str]], np.ndarray] | None:
    """Embedding similarity of names and row labels, or None without the model."""
    try:
        ctx.models.embed(["probe"])
    except Unavailable:
        return None

    def score(names: list[str], labels: list[str]) -> np.ndarray:
        found: np.ndarray = np.clip(ctx.models.embed(names) @ ctx.models.embed(labels).T, 0, 1)
        return found

    return score


def read_pages(
    doc: ParsedDocument,
    pages: list[int],
    variables: dict[str, dict[str, Any]],
    weights: dict[str, float],
    cut: Band,
    currency: str,
    meaning: Any = None,
    second: bool = False,
) -> tuple[list[Reading], list[Match], list[str]]:
    """Best reading of each figure over all tables on the given pages."""
    text = {p.number: p for p in doc.pages}
    best: dict[tuple[str, str, str | None], Reading] = {}
    weak: dict[str, Match] = {}
    notes: list[str] = []
    for number in dict.fromkeys(pages):
        tables = [] if second else [t for t in doc.tables if t.page == number]
        if not tables and (spare := table_from_text(text[number])):
            tables = [spare]
        for table in tables:
            readings, review, problems = read_table(table, text[number], variables, weights, cut, currency, meaning)
            notes += problems
            for r in readings:
                key = (r.variable, label_of(r.end), r.basis)
                if key not in best or r.score > best[key].score:
                    best[key] = r
            for m in review:
                weak.setdefault(m.variable, m)
    found = {k[0] for k in best}
    return list(best.values()), [m for v, m in weak.items() if v not in found], notes


def to_observation(
    reading: Reading, doc: ParsedDocument, file: RawDocument, label: DocumentLabel | None
) -> Observation:
    """A raw observation that points to the printed cell."""
    page = next(p for p in doc.pages if p.number == reading.page)
    flags = [] if reading.end.month == 3 else [f"ends:{reading.end.isoformat()}"]
    return Observation(
        firm_id=doc.firm_id or "",
        fiscal_year=label_of(reading.end),
        variable=reading.variable,
        value=reading.value,
        unit=reading.unit,
        currency=reading.unit.split(" ")[0],
        basis=reading.basis or (label.basis if label else "unknown"),
        comparative=reading.comparative,
        flags=[*flags, "scan"] if page.ocr else flags,
        provenance=Provenance(
            tier=SourceTier(file.tier),
            source_ref=f"{file.title or file.origin}, {file.doc_type.replace('_', ' ')}",
            locator=f"p. {reading.page}",
            box=reading.box,
            method="html_text" if doc.parser == "html" else "pdf_table",
            confidence=round(min(1.0, reading.score * page.quality), 4),
            licence=file.licence,
            document_id=file.id,
            quote=reading.quote,
        ),
    )


def weak_match(match: Match, doc: ParsedDocument, agent: str) -> ReviewItem:
    question = f'Is the line "{match.row.label}" the figure {match.variable.replace("_", " ")}?'
    payload = {
        "score": round(match.score, 3),
        "document_id": doc.document_id,
        "rival": match.rival,
        "label": match.row.label,
        "variable": match.variable,
    }
    return ReviewItem(
        kind="row_match", subject=f"{doc.firm_id} {match.variable}", question=question, payload=payload, raised_by=agent
    )


def matcher(ctx: Context) -> tuple[dict[str, float], Band]:
    table = ctx.config.load("thresholds")
    return table["match_weights"], band(table, "row_match")


def currency_of(ctx: Context, country: str | None) -> str:
    known: dict[str, str] = ctx.config.load("variables")["country_currency"]
    return known.get(country or "IN", "INR")
