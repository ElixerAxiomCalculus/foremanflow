from __future__ import annotations

import asyncio
from typing import Any

from app.contracts import (
    DocumentLabel,
    Firm,
    Observation,
    Page,
    ParsedDocument,
    Problem,
    RawDocument,
    Record,
    Result,
    SectionMap,
    Table,
    Task,
)
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.ids import slug
from app.nlp.extraction import currency_of, matcher, meaning_scorer, read_pages, to_observation, weak_match
from app.nlp.quantities import parse_number, unit_in_header
from app.nlp.statements import Reading, body_rows, clean_label, find_columns, has_figure, quote_of, table_from_text


def expense_notes(variables: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in variables.items() if v.get("note") == "other_expenses"}


def employee_note(variables: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in variables.items() if v.get("note") == "employee_cost"}


def segment_lines(table: Table, page: Page, currency: str) -> list[Reading]:
    """Revenue of each segment, from the heading to the first total."""
    head, rows = body_rows(table)
    columns = find_columns(head, rows, page.text)
    unit = unit_in_header(page.text[:1500], currency)
    if not columns or unit is None:
        return []
    newest = max(c.end for c in columns)
    out: list[Reading] = []
    inside = any(clean_label(h[0].text).startswith("segment revenue") for h in head if h)
    for row in rows:
        label = clean_label(row.label)
        if label.startswith("segment revenue"):
            inside = True
            continue
        if label.startswith(("total", "segment result", "inter segment", "revenue")):
            inside = False
        if not inside or not has_figure(row):
            continue
        for column in columns:
            cell = row.cells[column.index]
            value = parse_number(cell.text)
            if value is not None:
                name = f"segment_revenue:{slug(row.label)}"
                out.append(
                    Reading(
                        name,
                        value,
                        column.end,
                        column.end < newest,
                        column.basis,
                        unit,
                        page.number,
                        cell.box,
                        quote_of(row),
                        1.0,
                    )
                )
    return out


class NotesExtractor(BaseAgent):
    manifest = manifest(
        "M12.3",
        "Notes Extractor",
        "small_model",
        "ParsedDocument SectionMap DocumentLabel RawDocument Firm Observation",
        "Observation ReviewItem",
        "small",
        timeout_s=1800,
    )
    sub_agents = {
        "Materials and power notes": expense_notes,
        "Employee cost": employee_note,
        "Segment results": segment_lines,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        maps = [m for m in ctx.read(SectionMap) if m.firm_id]
        if not maps:
            return Result.missing("annual reports with a known firm")
        variables = ctx.config.load("variables")["variables"]
        groups = (expense_notes(variables), employee_note(variables))
        names = {k for g in groups for k in g}
        done = {
            o.provenance.document_id
            for o in ctx.read(Observation, history=True)
            if o.variable in names or o.variable.startswith("segment_revenue:")
        }
        docs = {d.document_id: d for d in ctx.read(ParsedDocument)}
        files = {f.id: f for f in ctx.read(RawDocument)}
        labels = {d.document_id: d for d in ctx.read(DocumentLabel)}
        countries = {f.firm_id: f.country for f in ctx.read(Firm)}
        weights, cut = matcher(ctx)
        meaning = await asyncio.to_thread(meaning_scorer, ctx)
        out: list[Record] = []
        problems = []
        for section in [m for m in maps if m.document_id not in done]:
            doc, file = docs[section.document_id], files[section.document_id]
            currency = currency_of(ctx, countries.get(section.firm_id or ""))
            found = 0
            for group in groups:
                readings, weak, _ = await asyncio.to_thread(
                    read_pages, doc, section.sections.get("notes", []), group, weights, cut, currency, meaning
                )
                found += len(readings)
                out += [to_observation(r, doc, file, labels.get(file.id)) for r in readings]
                out += [weak_match(m, doc, "M12.3") for m in weak]
            pages = {p.number: p for p in doc.pages}
            wanted = [pages[n] for n in section.sections.get("segment", []) if n in pages]
            drawn = [t for t in doc.tables if t.page in {p.number for p in wanted}]
            spare = [table_from_text(p) for p in wanted if p.number not in {t.page for t in drawn}]
            for table in [*drawn, *(t for t in spare if t)]:
                out += [
                    to_observation(r, doc, file, labels.get(file.id))
                    for r in segment_lines(table, pages[table.page], currency)
                ]
            if not found:
                problems.append(Problem(code="no_notes", message="No expense note could be read", subject=file.id))
        return Result.of(out, problems)
