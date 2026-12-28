from __future__ import annotations

import json
from typing import Any

from app.contracts import Fact, Problem, RawDocument, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.repository.vault import read_raw


def yearly_changes(values: dict[int, float]) -> dict[int, float]:
    return {y: round(100 * (values[y] / values[y - 1] - 1), 4) for y in sorted(values) if values.get(y - 1)}


def commodity_prices(code: str) -> bool:
    return code.startswith("FP.") or "PRICE" in code.upper()


def wage_and_power(code: str) -> bool:
    return any(w in code.upper() for w in ("WAGE", "POWER", "ELC"))


def exchange_rates(code: str) -> bool:
    return code.startswith("PA.NUS")


def kind_of(code: str) -> str:
    for name, test in (
        ("exchange_rate", exchange_rates),
        ("wage_power", wage_and_power),
        ("input_prices", commodity_prices),
    ):
        if test(code):
            return name
    return "other"


class PriceCostIndexAgent(BaseAgent):
    manifest = manifest("M15.4", "Price and Cost Index Agent", "worker", "RawDocument Fact", "Fact")
    sub_agents = {
        "Commodity prices": commodity_prices,
        "Wage and power indices": wage_and_power,
        "Exchange rates": exchange_rates,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        files = [f for f in ctx.read(RawDocument) if f.doc_type == "price_series"]
        if not files:
            return Result.missing("price series")
        labels = ctx.config.load("rules/market")["indicators"]
        done = {f.document_id for f in ctx.read(Fact) if f.topic == "price_index"}
        out: list[Record] = []
        problems = []
        for file in [f for f in files if f.id not in done]:
            try:
                head, rows = json.loads(read_raw(ctx.settings, file.sha256))
            except (ValueError, TypeError):
                problems.append(Problem(code="unreadable", message="The price file is not valid", subject=file.id))
                continue
            values = {int(r["date"]): float(r["value"]) for r in rows or [] if r["value"] is not None}
            if not values:
                problems.append(Problem(code="empty", message="The price file holds no values", subject=file.id))
                continue
            code = rows[0]["indicator"]["id"]
            label = labels.get(code, {}).get("label", rows[0]["indicator"].get("value", code))
            detail: dict[str, Any] = {
                "code": code,
                "kind": kind_of(code),
                "values": {str(y): v for y, v in sorted(values.items())},
                "changes": {str(y): v for y, v in yearly_changes(values).items()},
                "last_updated": head.get("lastupdated"),
                "last_year": max(values),
                "last_value": values[max(values)],
            }
            detail["last_change"] = yearly_changes(values).get(max(values))
            out.append(
                Fact(
                    subject=label,
                    topic="price_index",
                    statement=f"{label}, yearly values",
                    quote="",
                    tier=file.tier,
                    source_ref=f"World Bank {code}",
                    document_id=file.id,
                    dated=file.fetched_at.date(),
                    values=detail,
                )
            )
        return Result.of(out, problems)
