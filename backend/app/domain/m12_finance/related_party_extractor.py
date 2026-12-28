from __future__ import annotations

import asyncio
from typing import Any

from app.contracts import (
    DocumentLabel,
    Firm,
    Observation,
    ParsedDocument,
    RawDocument,
    Record,
    Result,
    SectionMap,
    Task,
)
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.nlp.extraction import currency_of, matcher, meaning_scorer, read_pages, to_observation, weak_match

Lines = dict[str, dict[str, Any]]


def group_purchases(table: Lines) -> Lines:
    return {"related_party:purchases": table["purchases_from_group"]}


def royalties(table: Lines) -> Lines:
    return {"related_party:royalties": table["royalties_to_group"]}


def group_sales(table: Lines) -> Lines:
    return {"related_party:sales": table["sales_to_group"]}


class RelatedPartyExtractor(BaseAgent):
    manifest = manifest(
        "M12.4",
        "Related-party Extractor",
        "small_model",
        "ParsedDocument SectionMap DocumentLabel RawDocument Firm Observation",
        "Observation ReviewItem",
        "small",
        timeout_s=900,
    )
    sub_agents = {"Purchases from parent": group_purchases, "Royalties": royalties, "Sales to group": group_sales}

    async def run(self, task: Task, ctx: Context) -> Result:
        maps = [m for m in ctx.read(SectionMap) if m.firm_id and m.sections.get("related_party")]
        if not maps:
            return Result.missing("related-party notes")
        table = ctx.config.get("rules/company", "related_party")
        lines = group_purchases(table) | royalties(table) | group_sales(table)
        done = {o.provenance.document_id for o in ctx.read(Observation, history=True) if o.variable in lines}
        docs = {d.document_id: d for d in ctx.read(ParsedDocument)}
        files = {f.id: f for f in ctx.read(RawDocument)}
        labels = {d.document_id: d for d in ctx.read(DocumentLabel)}
        countries = {f.firm_id: f.country for f in ctx.read(Firm)}
        weights, cut = matcher(ctx)
        meaning = await asyncio.to_thread(meaning_scorer, ctx)
        out: list[Record] = []
        for section in [m for m in maps if m.document_id not in done]:
            doc, file = docs[section.document_id], files[section.document_id]
            currency = currency_of(ctx, countries.get(section.firm_id or ""))
            found, weak, _ = await asyncio.to_thread(
                read_pages, doc, section.sections["related_party"], lines, weights, cut, currency, meaning
            )
            out += [to_observation(r, doc, file, labels.get(file.id)) for r in found]
            out += [weak_match(m, doc, "M12.4") for m in weak]
        return Result.of(out)
