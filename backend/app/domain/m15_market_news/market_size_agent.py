from __future__ import annotations

import asyncio
import re
from collections import defaultdict
from decimal import Decimal
from typing import Any

from app.contracts import Fact, IndustryScope, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.errors import Unavailable
from app.nlp.formatting import render
from app.nlp.passages import Passage, passages, seen_documents
from app.nlp.quantities import MONEY, convert_money, parse_quantity, split_unit


def collect_estimate(text: str, cues: list[str]) -> dict[str, Any] | None:
    """Money amount and year in a sentence about market size."""
    low = text.lower()
    if not any(c in low for c in cues):
        return None
    for m in MONEY.finditer(text):
        if not (m["scale"] and (m["before"] or m["after"])):
            continue
        amount = parse_quantity(m[0])
        year = re.search(r"\b(20\d\d)\b", text[m.end() :]) or re.search(r"\b(20\d\d)\b", text)
        if amount:
            forecast = bool(re.search(r"\b(projected|expected|forecast|will reach)\b", low))
            return {
                "value": float(amount.value),
                "unit": amount.unit,
                "year": int(year[1]) if year else None,
                "forecast": forecast,
            }
    return None


def definition(text: str, places: list[str], product: str) -> tuple[str, str]:
    """Place and scope that the estimate covers."""
    place = next((p for p in places if re.search(rf"\b{p}\b", text, re.IGNORECASE)), "not stated")
    stem = product.split()[-1].rstrip("s") if product else ""
    scope = (
        product
        if product and product in text.lower()
        else (f"{stem}s" if stem and stem in text.lower() else "not stated")
    )
    return ("global" if place == "world" else place), scope


def build_range(estimates: list[dict[str, Any]], unit: str) -> dict[str, Any] | None:
    """Lowest to highest estimate with the same place, scope and year."""
    values = []
    for e in estimates:
        try:
            values.append(float(convert_money(e["amount"], e["unit"], unit)))
        except ValueError:
            continue
    return {"low": min(values), "high": max(values), "estimates": len(values), "unit": unit} if values else None


class MarketSizeAgent(BaseAgent):
    manifest = manifest(
        "M15.3",
        "Market Size Agent",
        "small_model",
        "Chunk RawDocument IndustryScope Fact",
        "Fact",
        "small",
        timeout_s=900,
    )
    sub_agents = {
        "Estimate collector": collect_estimate,
        "Definition checker": definition,
        "Range builder": build_range,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        rules, scope = ctx.config.load("rules/market"), ctx.latest(IndustryScope)
        product = scope.product if scope else ""
        old = [f for f in ctx.read(Fact) if f.topic == "market_estimate"]
        done = seen_documents(old, ("market_estimate",))
        rows = passages(ctx, firms=False, kinds=("market_report", "news", "investor_presentation"))
        if not rows and not done:
            return Result.missing("market reports")
        found: list[tuple[Passage, dict[str, Any]]] = [
            (p, e)
            for p in rows
            if p.chunk.document_id not in done and (e := collect_estimate(p.text, rules["size_words"]))
        ]
        facts: list[Fact] = []
        for p, e in found:
            place, covers = definition(p.text, rules["places"], product)
            if covers == "not stated" and product:
                # The model decides only whether an unclear sentence is about this product.
                try:
                    score = (
                        await asyncio.to_thread(
                            ctx.models.entail, p.text, [f"This text is about the {product} market."]
                        )
                    )[0]
                except Unavailable:
                    score = 0.0
                if score < 0.5:
                    continue
                covers = product
            facts.append(
                p.fact(
                    "market_estimate",
                    covers,
                    f"Market size estimate, {place}, {e['year']}",
                    values=e | {"place": place, "scope": covers},
                )
            )
        groups: dict[tuple[str, str, int | None, bool, str], list[Fact]] = defaultdict(list)
        for f in [*old, *facts]:
            v = f.values
            groups[(v["place"], v["scope"], v["year"], v["forecast"], split_unit(v["unit"])[0])].append(f)
        out: list[Record] = [*facts]
        for (place, covers, year, forecast, currency), members in sorted(groups.items(), key=str):
            if year is None or forecast or not any(f in facts for f in members):
                continue
            unit = f"{currency} {'crore' if currency == 'INR' else 'million'}"
            found_range = build_range(
                [{"amount": Decimal(repr(f.values["value"])), "unit": f.values["unit"]} for f in members], unit
            )
            if found_range:
                found_range |= {f"{k}_text": render(found_range[k], "money", unit) for k in ("low", "high")}
                first = members[0]
                values = found_range | {
                    "place": place,
                    "scope": covers,
                    "year": year,
                    "sources": sorted({f.source_ref for f in members}),
                }
                out.append(
                    Fact(
                        subject=covers,
                        topic="market_size",
                        statement=f"Market size range, {place}, {year}",
                        quote=first.quote,
                        source_ref=first.source_ref,
                        document_id=first.document_id,
                        tier=first.tier,
                        dated=first.dated,
                        values=values,
                    )
                )
        return Result.of(out)
