from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from app.contracts import Firm, GapList, Observation, Peer, RawDocument, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def already_have(files: list[RawDocument], types: list[str], firm: str | None) -> list[RawDocument]:
    return [f for f in files if f.doc_type in types and (firm is None or f.firm_id == firm)]


def is_fresh(files: list[RawDocument], now: datetime, max_age_days: int) -> bool:
    return any(now - f.fetched_at <= timedelta(days=max_age_days) for f in files)


def gap_list(needed: dict[str, dict[str, Any]], state: dict[str, str]) -> GapList:
    """Set difference between what the run needs and what is stored."""
    by = {s: sorted(k for k in needed if state[k] == s) for s in ("present", "missing", "stale")}
    return GapList(needed=sorted(needed), **by)


class RepositoryLookup(BaseAgent):
    manifest = manifest("M06.1", "Repository Lookup", "worker", "Peer RawDocument Observation Firm", "GapList")
    sub_agents = {"Already-have test": already_have, "Freshness rule": is_fresh, "Gap list": gap_list}

    async def run(self, task: Task, ctx: Context) -> Result:
        table = ctx.config.load("retrieval")
        firms = [p.firm_id for p in ctx.read(Peer) if p.decision == "include"]
        files = ctx.read(RawDocument)
        imported = {o.firm_id for o in ctx.read(Observation) if o.company_id is None}
        filers = {f.firm_id for f in ctx.read(Firm) if f.identifiers.get("cik")}
        needed: dict[str, dict[str, Any]] = {}
        state: dict[str, str] = {}
        for topic, need in table["needs"].items():
            for firm in firms if need["scope"] == "firm" else [None]:
                key = f"{topic}:{firm or '*'}"
                needed[key] = need
                types = table["have_types"][topic]
                # A printed report does not replace the tagged filing of the same firm.
                if topic == "finance" and firm in filers:
                    types = [t for t in types if t != "annual_report"]
                found = already_have(files, types, firm)
                if topic == "finance" and firm in imported:
                    state[key] = "present"
                elif not found:
                    state[key] = "missing"
                else:
                    state[key] = "present" if is_fresh(found, ctx.clock.now(), need["max_age_days"]) else "stale"
        return Result.of([gap_list(needed, state)])
