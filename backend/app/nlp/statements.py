from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

import numpy as np
from rapidfuzz import fuzz
from scipy.optimize import linear_sum_assignment

from app.contracts import Cell, Page, Table
from app.nlp.periods import period_end
from app.nlp.quantities import parse_number, unit_in_header

Box = tuple[float, float, float, float]
Meaning = Callable[[list[str], list[str]], np.ndarray] | None


@dataclass(frozen=True)
class Row:
    label: str
    cells: list[Cell]


@dataclass(frozen=True)
class Column:
    index: int
    end: date
    basis: str | None


@dataclass(frozen=True)
class Match:
    variable: str
    row: Row
    score: float
    decision: str
    rival: str | None = None


@dataclass(frozen=True)
class Reading:
    variable: str
    value: Decimal
    end: date
    comparative: bool
    basis: str | None
    unit: str
    page: int
    box: Box | None
    quote: str
    score: float


def clean_label(text: str) -> str:
    """Drop numbering, bracketed notes and small words."""
    low = re.sub(r"\(.*?\)", " ", text.lower())
    low = re.sub(r"^\s*(?:[ivx]+|[a-z]|\d+)[.)]\s*", " ", low)
    low = re.sub(r"\b(less|add|of|and|the|for|to|on|in)\b|[^a-z ]", " ", low)
    return re.sub(r"\s+", " ", low).strip()


def text_likeness(label: str, names: list[str]) -> float:
    mine = clean_label(label)
    if not mine:
        return 0.0
    best = 0.0
    for name in names:
        other = clean_label(name)
        score = fuzz.token_sort_ratio(mine, other) / 100
        if mine.startswith("total") != other.startswith("total"):
            score *= 0.7
        best = max(best, score)
    return best


def body_rows(table: Table) -> tuple[list[list[Cell]], list[Row]]:
    """Header rows, then labelled rows; a label broken over two lines is joined."""
    first = next(
        (i for i, row in enumerate(table.rows) if row and row[0].text and any(is_figure(c.text) for c in row[1:])),
        len(table.rows),
    )
    head, rows, pending = table.rows[:first], [], ""
    for row in table.rows[first:]:
        label = row[0].text if row else ""
        if label and not any(is_figure(c.text) for c in row[1:]):
            pending = label
            rows.append(Row(label, row))
            continue
        if pending and label[:1].islower():
            label = f"{pending} {label}"
            rows.pop()
        pending = ""
        rows.append(Row(label, row))
    return head, rows


def is_figure(text: str) -> bool:
    return parse_number(text) is not None and period_only(text) is None


def period_only(text: str) -> str | None:
    return text if re.fullmatch(r"\s*(?:FY\s*)?20\d\d(?:\s*[-–/]\s*\d{2,4})?\s*", text, re.IGNORECASE) else None


def find_columns(head: list[list[Cell]], rows: list[Row], page_text: str) -> list[Column]:
    """Year columns; the note-number column is left out."""
    width = max((len(r.cells) for r in rows), default=0)
    titles = [" ".join(h[i].text for h in head if i < len(h)) for i in range(width)]
    numeric = []
    for i in range(1, width):
        texts = [r.cells[i].text for r in rows if i < len(r.cells) and r.cells[i].text.strip()]
        figures = [t for t in texts if parse_number(t) is not None]
        if not figures or len(figures) < 0.5 * len(texts):
            continue
        short = all(re.fullmatch(r"\d{1,2}", t.strip()) for t in figures)
        if re.search(r"\b(note|notes|sch|schedule)\b", titles[i], re.I) or (short and period_end(titles[i]) is None):
            continue
        numeric.append(i)
    ends = {i: period_end(titles[i]) for i in numeric}
    if any(e is None for e in ends.values()):
        printed = [e for e in map(period_end, re.findall(DATES, page_text[:1500], re.I)) if e]
        order = list(dict.fromkeys(printed))[: len(numeric)]
        if len(order) == len(numeric):
            ends = dict(zip(numeric, order, strict=True))
    out, basis = [], None
    for i in range(1, width):
        low = titles[i].lower()
        basis = next((b for b in ("standalone", "consolidated") if b in low), basis)
        end = ends.get(i)
        if end:
            out.append(Column(i, end, basis))
    return out


DATES = (
    r"(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?\s*(?:\d{1,2}(?:st|nd|rd|th)?,?\s*)?20\d\d"
    r"|\d{1,2}[./-]\d{1,2}[./-]20\d\d|20\d\d\s*[-–/]\s*\d{2,4})"
)


def match_rows(
    rows: list[Row], variables: dict[str, dict[str, Any]], weights: dict[str, float], cut: Any, meaning: Meaning = None
) -> list[Match]:
    """Optimal one-to-one matching with a dummy row for "no match"."""
    usable = [r for r in rows if r.label]
    if not usable or not variables:
        return []
    names = {v: [*item["synonyms"], item["label"]] for v, item in variables.items()}
    text = np.array([[text_likeness(r.label, names[v]) for r in usable] for v in variables])
    place = np.arange(len(usable)) / max(1, len(usable) - 1)
    order = np.array([1 - abs(place - i / max(1, len(variables) - 1)) for i in range(len(variables))])
    parts = [(weights["text"], text), (weights["order"], order)]
    if meaning is not None:
        parts.append((weights["meaning"], meaning([names[v][0] for v in variables], [r.label for r in usable])))
    score = np.sum([w * p for w, p in parts], axis=0) / sum(w for w, _ in parts)
    cost = np.hstack([1 - score, np.full((len(variables), len(variables)), 1 - cut.reject)])
    chosen = dict(zip(*map(np.ndarray.tolist, linear_sum_assignment(cost)), strict=True))
    out = []
    for i, name in enumerate(variables):
        j = chosen[i]
        if j >= len(usable):
            continue
        rival = next(
            (r.label for k, r in enumerate(usable) if k != j and text[i, k] >= text[i, j] - 0.02 and has_figure(r)),
            None,
        )
        decision = "review" if rival else cut.decide(float(score[i, j]))
        out.append(Match(name, usable[j], float(score[i, j]), decision, rival))
    return out


def has_figure(row: Row) -> bool:
    return any(is_figure(c.text) for c in row.cells[1:])


def quote_of(row: Row) -> str:
    return " ".join(c.text for c in row.cells if c.text)


def read_table(
    table: Table,
    page: Page,
    variables: dict[str, dict[str, Any]],
    weights: dict[str, float],
    cut: Any,
    currency: str = "INR",
    meaning: Meaning = None,
) -> tuple[list[Reading], list[Match], list[str]]:
    """Accepted readings, weak matches and the reasons for anything left out."""
    head, rows = body_rows(table)
    columns = find_columns(head, rows, page.text)
    matches = match_rows([r for r in rows if has_figure(r)], variables, weights, cut, meaning)
    if not matches:
        return [], [], []
    if not columns:
        return [], [], [f"page {page.number}: no year columns found"]
    title = " ".join([table.caption, *(c.text for h in head for c in h)])
    unit = unit_in_header(title, currency) or unit_in_header(page.text[:1500], currency)
    if unit is None:
        return [], [], [f"page {page.number}: no unit is printed"]
    newest = max(c.end for c in columns)
    out = []
    for match in matches:
        if match.decision != "accept":
            continue
        for column in columns:
            cell = match.row.cells[column.index] if column.index < len(match.row.cells) else Cell(text="")
            value = parse_number(cell.text)
            if value is None:
                continue
            out.append(
                Reading(
                    match.variable,
                    value,
                    column.end,
                    column.end < newest,
                    column.basis,
                    unit,
                    page.number,
                    cell.box,
                    quote_of(match.row),
                    round(match.score, 4),
                )
            )
    return out, [m for m in matches if m.decision == "review"], []


def table_from_text(page: Page) -> Table | None:
    """Second way to read a statement: each printed line as a label and its figures."""
    ends = list(dict.fromkeys(re.findall(DATES, page.text[:1500], re.I)))
    lines: list[tuple[str, list[str]]] = []
    for line in page.text.splitlines():
        if not line.strip() or re.search(DATES, line, re.I):
            continue
        found = re.match(r"^(.*?[A-Za-z).])\s+((?:\(?-?[\d,]+(?:\.\d+)?\)?\s*|[-–]\s*)+)$", line.strip())
        lines.append((found[1], found[2].split()) if found else (line.strip(), []))
    printed = [len(figures) for _, figures in lines if figures]
    if len(printed) < 3:
        return None
    width = min(2, max(printed), len(ends) or 2)
    rows = [
        [Cell(text=label), *(Cell(text=f) for f in (figures[-width:] or [""] * width))]
        for label, figures in lines
        if not figures or len(figures) >= width
    ]
    head = [Cell(text="Particulars"), *(Cell(text=e) for e in ends[-width:])]
    return Table(page=page.number, index=99, rows=[head, *rows] if len(head) == width + 1 else rows)
