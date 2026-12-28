from __future__ import annotations

from typing import Any

from app.analysis.panel_cells import cells_of, latest_sales
from app.contracts import Firm, IndustryScope, Observation, Peer, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def is_leader(rank: float, cuts: dict[str, float]) -> bool:
    return rank > cuts["mid_tier"]


def smaller_band(rank: float, cuts: dict[str, float]) -> str:
    return "small" if rank <= cuts["small"] else "mid_tier"


def chain_place(codes: list[str], chain: dict[str, Any], own: list[str]) -> str | None:
    """Supplier or customer of the industry, from its industry code."""
    for code in own:
        row = chain.get(code)
        if row is None or any(c.startswith(code) for c in codes):
            continue
        for place in ("upstream", "downstream"):
            if any(c.startswith(p) for c in codes for p in row[place]):
                return place
    return None


class RoleLabeller(BaseAgent):
    manifest = manifest("M05.4", "Role Labeller", "worker", "Peer Firm IndustryScope Observation", "Peer")
    sub_agents = {"Leader": is_leader, "Mid-tier or small": smaller_band, "Upstream or downstream": chain_place}

    async def run(self, task: Task, ctx: Context) -> Result:
        peers = ctx.read(Peer)
        if not peers:
            return Result.missing("peers")
        cuts = ctx.config.load("analysis")["size_bands"]
        chain = ctx.config.load("scope/codes")["chain"]
        scope = ctx.latest(IndustryScope)
        own = [c.code for c in scope.codes if c.system == "NIC"] if scope else []
        firms = {f.firm_id: f for f in ctx.read(Firm)}
        rows = [o for o in ctx.read(Observation) if o.company_id is None]
        sales = latest_sales(cells_of(rows, ctx.config.get("variables", "canonical_unit")))
        makers = [p.firm_id for p in peers if p.decision != "exclude" and p.firm_id in sales]
        order = sorted(makers, key=lambda f: sales[f])
        out: list[Record] = []
        for peer in peers:
            place = chain_place(firms[peer.firm_id].codes, chain, own) if peer.firm_id in firms else None
            if place:
                out.append(peer.revise(role=place, decision="exclude", reason=f"{place} of the industry, not a maker"))
            elif peer.firm_id in order:
                rank = (order.index(peer.firm_id) + 1) / len(order)
                out.append(peer.revise(role="leader" if is_leader(rank, cuts) else smaller_band(rank, cuts)))
        return Result.of(out)
