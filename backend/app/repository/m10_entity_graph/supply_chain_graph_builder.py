from __future__ import annotations

import asyncio
import re
from collections import defaultdict
from itertools import permutations
from typing import Any

from app.contracts import Edge, Firm, IndustryScope, Peer, Problem, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.errors import Unavailable
from app.core.ids import slug
from app.domain.industry import is_bearings
from app.nlp.hub import ModelHub
from app.nlp.names import normalise_name
from app.nlp.passages import Passage, passages
from app.nlp.text import short_quote
from app.nlp.thresholds import Band, band


def supplier_pairs(
    models: ModelHub, text: str, names: list[str], rules: dict[str, Any], cut: Band
) -> dict[tuple[str, str], float]:
    """Supplier and buyer names whose relation the sentence supports."""
    pairs = list(permutations(names[: rules["max_names"]], 2))
    claims = [(text, c.format(a=a, b=b)) for a, b in pairs for c in rules["supplies"]]
    if not claims:
        return {}
    scores = models.entail_pairs(claims)
    width = len(rules["supplies"])
    # Every wording must hold; a sentence that only names two firms often fits one of them.
    best = {p: min(scores[i * width : (i + 1) * width]) for i, p in enumerate(pairs)}
    # Both directions cannot be the point of one sentence; keep the stronger one.
    return {(a, b): s for (a, b), s in best.items() if cut.decide(s) == "accept" and s > best[(b, a)]}


def buyers_of(edges: list[Edge]) -> dict[str, list[str]]:
    """Known buyers of each supplier."""
    out: dict[str, set[str]] = defaultdict(set)
    for e in edges:
        if e.relation == "supplies":
            out[e.source].add(e.target)
    return {k: sorted(v) for k, v in sorted(out.items())}


def skeleton(rules: dict[str, Any], peers: list[Peer]) -> list[Edge]:
    """Industry links, with upstream and downstream firms tied to the bearing industry."""
    out = [
        Edge(source=a, target=b, relation="feeds", confidence=1.0, evidence="industry skeleton")
        for a, b in rules["skeleton"]
    ]
    for p in peers:
        if p.role in rules["roles"]:
            industry = rules["roles"][p.role]
            ends = (p.firm_id, industry) if p.role == "upstream" else (industry, p.firm_id)
            out.append(Edge(source=ends[0], target=ends[1], relation="feeds", confidence=0.7, evidence=p.reason))
    return out


class SupplyChainGraphBuilder(BaseAgent):
    manifest = manifest(
        "M10.3",
        "Supply-chain Graph Builder",
        "small_model",
        "Chunk RawDocument Firm Peer Edge IndustryScope",
        "Edge",
        "small",
        timeout_s=1800,
    )
    sub_agents = {"Supplier edges": supplier_pairs, "Buyer edges": buyers_of, "Input-output skeleton": skeleton}

    async def run(self, task: Task, ctx: Context) -> Result:
        rules = ctx.config.load("rules/supply_chain")
        cut = band(ctx.config.load("thresholds"), "relation")
        known = {normalise_name(n): f.firm_id for f in ctx.read(Firm) for n in (f.name, *f.aliases)}
        old = {(e.source, e.target, e.relation) for e in ctx.read(Edge)}
        cue = re.compile(rf"\b(?:{'|'.join(rules['cues'])})\b", re.IGNORECASE)
        rows = [p for p in passages(ctx, firms=False) if cue.search(p.text)]
        chain = skeleton(rules, ctx.read(Peer)) if is_bearings(ctx.latest(IndustryScope)) else []
        found = [e for e in chain if (e.source, e.target, e.relation) not in old]
        problems = []
        try:
            for p in rows:
                found += await self._read(ctx, p, rules, cut, known)
        except Unavailable:
            problems.append(Problem(code="no_model", message="Supply relations were not read"))
        out: list[Record] = [*{(e.source, e.target, e.relation, e.source_ref): e for e in found}.values()]
        return Result.of(out, problems)

    async def _read(
        self, ctx: Context, p: Passage, rules: dict[str, Any], cut: Band, known: dict[str, str]
    ) -> list[Edge]:
        spans = await asyncio.to_thread(ctx.models.entities, p.text, ["company"], 0.5)
        names = list(dict.fromkeys(s.text for s in spans))
        pairs = await asyncio.to_thread(supplier_pairs, ctx.models, p.text, names, rules, cut)
        ids = {n: known.get(normalise_name(n), slug(n)) for n in names}
        return [
            Edge(
                source=ids[a],
                target=ids[b],
                relation="supplies",
                confidence=round(score, 4),
                evidence=short_quote(p.text),
                source_ref=p.source,
                tier=p.chunk.tier,
                company_id=p.chunk.company_id,
            )
            for (a, b), score in pairs.items()
            if ids[a] != ids[b]
        ]
