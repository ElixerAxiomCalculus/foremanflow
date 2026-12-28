from __future__ import annotations

from app.assurance.claim_maker import ClaimMaker, redo_reasons
from app.contracts import AnalysisResult, ControlNote, Fact, Peer, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def context_claims(make: ClaimMaker, facts: list[Fact], share: AnalysisResult | None, most: int = 3) -> None:
    """Price changes and, when a total exists, the share range."""
    for f in [f for f in facts if f.topic == "price_index" and f.values.get("last_change") is not None][:most]:
        slots = {"label": (f, "subject"), "change": (f, "values/last_change"), "year": (f, "values/last_year")}
        make.add("price_change", slots, [f], "high", 0.02)
    if share and share.values.get("company"):
        make.add(
            "market_share", {"low": (share, "company/low"), "high": (share, "company/high")}, [share], "medium", 0.05
        )


def event_claims(make: ClaimMaker, facts: list[Fact], peers: dict[str, Peer], most: int = 5) -> None:
    """Dated events; a single publisher is said to be single."""
    events = [
        f
        for f in facts
        if f.topic == "event" and f.dated and f.firm_id in peers and f.values.get("date_check") == "dated"
    ]
    events.sort(key=lambda f: (f.values.get("status") != "two sources", -(f.dated.toordinal() if f.dated else 0), f.id))
    for f in events[:most]:
        name = "event_two" if f.values.get("status") == "two sources" else "event_single"
        slots = {"date": (f, "dated"), "firm": (peers[f.firm_id or ""], "name"), "event": (f, "values/label")}
        make.add(name, slots, [f], "medium" if name == "event_two" else "low", 0.03 * f.confidence, [f.quote])


def size_claims(make: ClaimMaker, facts: list[Fact], most: int = 2) -> None:
    sizes = sorted((f for f in facts if f.topic == "market_size"), key=lambda f: -f.values["year"])
    for f in sizes[:most]:
        slots = {
            "place": (f, "values/place"),
            "year": (f, "values/year"),
            "low": (f, "values/low_text"),
            "high": (f, "values/high_text"),
            "estimates": (f, "values/estimates"),
        }
        make.add("market_size", slots, [f], "low" if f.values["estimates"] < 2 else "medium", 0.04)


class MarketInterpreter(BaseAgent):
    manifest = manifest("M21.3", "Market Interpreter", "worker", "Fact AnalysisResult Peer ControlNote", "Claim")
    sub_agents = {"Context claims": context_claims, "Event claims": event_claims, "Size claims": size_claims}

    async def run(self, task: Task, ctx: Context) -> Result:
        facts = [f for f in ctx.read(Fact) if f.topic in ("event", "price_index", "market_size")]
        share = next((r for r in ctx.read(AnalysisResult) if r.topic == "market_share"), None)
        if not facts and share is None:
            return Result.missing("market facts")
        peers = {p.firm_id: p for p in ctx.read(Peer) if p.decision == "include"}
        unit = ctx.config.get("variables", "canonical_unit")
        make = ClaimMaker(
            ctx.config.load("templates/claims"), 300, unit, task.loop, redo_reasons(ctx.read(ControlNote), task.loop)
        )
        event_claims(make, facts, peers)
        size_claims(make, facts)
        context_claims(make, facts, share)
        return Result.of([*make.claims])
