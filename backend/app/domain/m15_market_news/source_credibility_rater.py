from __future__ import annotations

from datetime import date
from typing import Any

from app.contracts import Fact, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def publisher_tier(name: str, table: dict[str, list[str]]) -> str:
    host = name.lower().removeprefix("www.")
    for tier, hosts in table.items():
        if any(host == h or host.endswith("." + h) for h in hosts):
            return tier
    return "other"


def two_sources(publishers: list[str]) -> bool:
    """At least two different named outlets."""
    return len({p.lower().removeprefix("www.") for p in publishers if p and p != "unknown"}) >= 2


def date_check(dated: date | None, today: date, years: int) -> str:
    if dated is None:
        return "no date"
    if dated > today:
        return "date in the future"
    return "old" if (today - dated).days > 365 * years else "dated"


class SourceCredibilityRater(BaseAgent):
    manifest = manifest("M15.2", "Source Credibility Rater", "worker", "Fact", "Fact")
    sub_agents = {"Publisher tier": publisher_tier, "Two-source rule": two_sources, "Date and author check": date_check}

    async def run(self, task: Task, ctx: Context) -> Result:
        events = [f for f in ctx.read(Fact) if f.topic == "event"]
        if not events:
            return Result.missing("events")
        table: dict[str, Any] = ctx.config.load("rules/events")
        out: list[Record] = []
        for f in [f for f in events if "status" not in f.values]:
            names = f.values.get("publishers", [])
            tiers = [publisher_tier(n, table["publishers"]) for n in names] or ["other"]
            both, day = two_sources(names), date_check(f.dated, ctx.clock.today(), table["max_age_years"])
            score = max(table["credibility"][t] for t in tiers) + (table["credibility"]["second_source"] if both else 0)
            if day != "dated":
                score *= 0.5
            status = "two sources" if both else "single source"
            values = f.values | {"status": status, "publisher_tier": tiers[0], "date_check": day}
            out.append(f.revise(confidence=round(min(1.0, score), 3), values=values))
        return Result.of(out)
