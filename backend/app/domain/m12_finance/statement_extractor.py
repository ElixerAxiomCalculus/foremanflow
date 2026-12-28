from __future__ import annotations

import asyncio
from typing import Any

from app.contracts import (
    DocumentLabel,
    Firm,
    Observation,
    ParsedDocument,
    Problem,
    QualityFlag,
    RawDocument,
    Record,
    Result,
    SectionMap,
    Task,
)
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.nlp.extraction import currency_of, matcher, meaning_scorer, read_pages, to_observation, weak_match

STATEMENTS = ("profit_and_loss", "balance_sheet", "cash_flow")


def items_of(statement: str, variables: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in variables.items() if v["statement"] == statement}


def profit_and_loss(variables: dict[str, Any]) -> dict[str, Any]:
    return items_of("profit_and_loss", variables)


def balance_sheet(variables: dict[str, Any]) -> dict[str, Any]:
    return items_of("balance_sheet", variables)


def cash_flow(variables: dict[str, Any]) -> dict[str, Any]:
    return items_of("cash_flow", variables)


GROUPS = {"profit_and_loss": profit_and_loss, "balance_sheet": balance_sheet, "cash_flow": cash_flow}


def rejected_cells(flags: list[QualityFlag], rows: list[Observation]) -> list[Observation]:
    """Current printed values that a check rejected."""
    bad = {(f.firm_id, f.fiscal_year, f.variable) for f in flags if f.severity == "reject"}
    whole = {(a, b) for a, b, c in bad if c is None}
    return [
        o
        for o in rows
        if o.provenance.method in ("pdf_table", "html_text")
        and ((o.firm_id, o.fiscal_year, o.variable) in bad or (o.firm_id, o.fiscal_year) in whole)
    ]


class StatementExtractor(BaseAgent):
    manifest = manifest(
        "M12.2",
        "Statement Extractor",
        "small_model",
        "ParsedDocument SectionMap DocumentLabel RawDocument Firm Observation QualityFlag",
        "Observation ReviewItem",
        "small",
        timeout_s=1800,
    )
    sub_agents = {"Profit and loss": profit_and_loss, "Balance sheet": balance_sheet, "Cash flow": cash_flow}

    async def run(self, task: Task, ctx: Context) -> Result:
        maps = [m for m in ctx.read(SectionMap) if m.firm_id]
        if not maps:
            return Result.missing("annual reports with a known firm")
        docs = {d.document_id: d for d in ctx.read(ParsedDocument)}
        variables = ctx.config.load("variables")["variables"]
        weights, cut = matcher(ctx)
        meaning = await asyncio.to_thread(meaning_scorer, ctx)
        if task.loop:
            return self._read_again(ctx, docs, {m.document_id: m for m in maps}, variables, weights, cut)
        files = {f.id: f for f in ctx.read(RawDocument)}
        labels = {d.document_id: d for d in ctx.read(DocumentLabel)}
        countries = {f.firm_id: f.country for f in ctx.read(Firm)}
        statement_items = {k for g in GROUPS.values() for k in g(variables)}
        done = {o.provenance.document_id for o in ctx.read(Observation, history=True) if o.variable in statement_items}
        out: list[Record] = []
        problems = []
        for section in [m for m in maps if m.document_id not in done]:
            doc, file = docs[section.document_id], files[section.document_id]
            currency = currency_of(ctx, countries.get(section.firm_id or ""))
            for name, group in GROUPS.items():
                pages = section.sections.get(name, [])
                if not pages:
                    problems.append(
                        Problem(code="no_section", message=f"No {name.replace('_', ' ')} found", subject=file.id)
                    )
                    continue
                readings, weak, notes = await asyncio.to_thread(
                    read_pages, doc, pages, group(variables), weights, cut, currency, meaning
                )
                out += [to_observation(r, doc, file, labels.get(file.id)) for r in readings]
                out += [weak_match(m, doc, "M12.2") for m in weak]
                problems += [Problem(code="unread_table", message=n, subject=file.id) for n in notes]
        return Result.of(out, problems)

    def _read_again(self, ctx: Context, docs: Any, maps: Any, variables: Any, weights: Any, cut: Any) -> Result:
        """Loop A: read rejected cells from the page text instead of the table."""
        out: list[Record] = []
        for row in rejected_cells(ctx.read(QualityFlag), ctx.read(Observation)):
            doc = docs.get(row.provenance.document_id)
            statement = variables.get(row.variable, {}).get("statement")
            if doc is None or statement not in GROUPS:
                continue
            page = int((row.provenance.locator or "p. 0").split()[-1])
            readings, _, _ = read_pages(
                doc, [page], GROUPS[statement](variables), weights, cut, row.currency or "INR", second=True
            )
            printed = next(
                (r for r in readings if r.variable == row.variable and r.comparative == row.comparative), None
            )
            older = printed_version(ctx, row)
            if printed and printed.value != older.value:
                source = row.provenance.model_copy(update={"box": None, "quote": printed.quote})
                out.append(
                    row.revise(
                        value=printed.value,
                        unit=printed.unit,
                        currency=printed.unit.split(" ")[0],
                        fiscal_year=older.fiscal_year,
                        stage="raw",
                        price_base=None,
                        provenance=source,
                    )
                )
        return Result.of(out)


def printed_version(ctx: Context, row: Observation) -> Observation:
    """The newest version that still holds the printed value."""
    by_id = {o.id: o for o in ctx.read(Observation, history=True)}
    while row.stage not in ("raw", "verified") and row.supersedes in by_id:
        row = by_id[row.supersedes]
    return row
