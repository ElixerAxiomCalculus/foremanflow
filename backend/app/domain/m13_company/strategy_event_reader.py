from __future__ import annotations

import asyncio
from typing import Any

from app.contracts import Fact, Problem, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.errors import Unavailable
from app.nlp.events import classify
from app.nlp.hub import ModelHub
from app.nlp.passages import passages
from app.nlp.thresholds import Band, band


def of_class(models: ModelHub, texts: list[str], table: dict[str, Any], cut: Band, name: str) -> dict[int, float]:
    return {i: s for i, (_, s) in classify(models, texts, table["classes"], [name], cut).items()}


def expansions(models: ModelHub, texts: list[str], table: dict[str, Any], cut: Band) -> dict[int, float]:
    return of_class(models, texts, table, cut, "expansion")


def alliances(models: ModelHub, texts: list[str], table: dict[str, Any], cut: Band) -> dict[int, float]:
    return of_class(models, texts, table, cut, "merger_alliance")


def launches(models: ModelHub, texts: list[str], table: dict[str, Any], cut: Band) -> dict[int, float]:
    return of_class(models, texts, table, cut, "product_launch")


READERS = {"expansion": expansions, "merger_alliance": alliances, "product_launch": launches}


class StrategyEventReader(BaseAgent):
    manifest = manifest(
        "M13.3",
        "Strategy and Event Reader",
        "small_model",
        "Chunk RawDocument Peer Fact",
        "Fact",
        "small",
        timeout_s=1800,
    )
    sub_agents = {"Expansion and capex": expansions, "Mergers and alliances": alliances, "Product launches": launches}

    async def run(self, task: Task, ctx: Context) -> Result:
        table = ctx.config.load("rules/events")
        cut = band(ctx.config.load("thresholds"), "event_class")
        done = {f.document_id for f in ctx.read(Fact) if f.topic == "strategy"}
        kinds = ("annual_report", "investor_presentation", "company_page")
        rows = [p for p in passages(ctx, kinds=kinds) if p.chunk.document_id not in done]
        if not rows and not done:
            return Result.missing("company reports or pages")
        out: list[Record] = []
        try:
            for name, read in READERS.items():
                for i, score in (await asyncio.to_thread(read, ctx.models, [p.text for p in rows], table, cut)).items():
                    label = name.replace("_", " and ")
                    out.append(
                        rows[i].fact(
                            "strategy", name, f"The firm states: {label}", confidence=score, values={"event_type": name}
                        )
                    )
        except Unavailable:
            return Result.of(out, [Problem(code="no_model", message="Strategy statements were not read")])
        return Result.of(out)
