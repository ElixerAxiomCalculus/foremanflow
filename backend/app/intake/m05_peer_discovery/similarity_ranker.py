from __future__ import annotations

import asyncio

import numpy as np

from app.analysis.panel_cells import cells_of, latest_sales
from app.contracts import Chunk, Edge, Firm, IndustryScope, Observation, Peer, Problem, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.errors import Unavailable
from app.nlp.hub import ModelHub


def product_match(models: ModelHub, product: str, texts: list[str]) -> np.ndarray:
    """Cosine of the product with each firm's text."""
    found: np.ndarray = models.embed(texts) @ models.embed([product])[0]
    return found


def segment_share(rows: list[Observation], product: str) -> float | None:
    """Share of segment sales whose name holds a word of the product."""
    parts = {}
    for o in sorted(rows, key=lambda r: r.fiscal_year):
        if o.variable.startswith("segment_revenue:") and not o.comparative:
            parts[o.variable.split(":", 1)[1]] = float(o.value)
    total = sum(parts.values())
    if not total:
        return None
    stems = {w.rstrip("s") for w in product.split() if len(w) > 3}
    return sum(v for k, v in parts.items() if any(s in k for s in stems)) / total


def size_band(sales: float, everyone: list[float], cuts: dict[str, float]) -> str:
    rank = float(np.mean([s <= sales for s in everyone]))
    if rank <= cuts["small"]:
        return "small"
    return "mid_tier" if rank <= cuts["mid_tier"] else "large"


class SimilarityRanker(BaseAgent):
    manifest = manifest(
        "M05.2",
        "Similarity Ranker",
        "small_model",
        "Peer Firm IndustryScope Chunk Observation Edge",
        "Peer",
        "small",
        timeout_s=900,
    )
    sub_agents = {
        "Product embedding match": product_match,
        "Segment-share filter": segment_share,
        "Size band": size_band,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        peers, scope = ctx.read(Peer), ctx.latest(IndustryScope)
        if not peers or scope is None:
            return Result.missing("peers and scope")
        firms = {f.firm_id: f for f in ctx.read(Firm)}
        rows = [o for o in ctx.read(Observation) if o.company_id is None]
        unit = ctx.config.get("variables", "canonical_unit")
        cuts = ctx.config.load("analysis")["size_bands"]
        sales = latest_sales(cells_of(rows, unit))
        count = {p.firm_id: sum(o.firm_id == p.firm_id for o in rows) for p in peers}
        text: dict[str, list[str]] = {}
        for chunk in ctx.read(Chunk):
            if chunk.firm_id:
                text.setdefault(chunk.firm_id, []).append(chunk.text)
        described = {
            p.firm_id: " ".join(
                [firms[p.firm_id].description if p.firm_id in firms else "", *text.get(p.firm_id, [])[:3]]
            ).strip()
            for p in peers
        }
        twins: dict[str, str] = {}
        for edge in [e for e in ctx.read(Edge) if e.relation == "same_as"]:
            if edge.source in count and edge.target in count:
                keep, drop = sorted((edge.source, edge.target), key=lambda f: (-count[f], not described[f], f))
                twins[drop] = keep
        named = [k for k, v in described.items() if v]
        problems, close = [], {}
        try:
            scores = await asyncio.to_thread(product_match, ctx.models, scope.product, [described[k] for k in named])
            close = dict(zip(named, map(float, scores), strict=True))
        except Unavailable:
            problems.append(Problem(code="no_model", message="The likeness of the peers was not scored"))
        out: list[Record] = []
        for peer in peers:
            firm = peer.firm_id
            changes: dict[str, object] = {}
            if firm in close:
                changes["similarity"] = round(close[firm], 4)
            if firm in sales:
                changes["size_band"] = size_band(sales[firm], list(sales.values()), cuts)
            share = segment_share([o for o in rows if o.firm_id == firm], scope.product)
            if share is not None:
                changes["segment"] = f"{share:.0%} of segment sales"
            if firm in twins:
                changes |= {"decision": "exclude", "reason": f"same company as {twins[firm]}"}
            if changes:
                out.append(peer.revise(**changes))
        return Result.of(out, problems)
