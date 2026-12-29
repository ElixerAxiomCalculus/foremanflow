from __future__ import annotations

import asyncio

from app.contracts import (
    Chunk,
    Evidence,
    Firm,
    IndustryScope,
    Observation,
    Peer,
    Problem,
    RawDocument,
    Record,
    Result,
    SourceTier,
    Task,
)
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.errors import Unavailable
from app.nlp.text import sentences, short_quote
from app.nlp.thresholds import Band, band
from app.repository.search import search

CLAIM = "This company manufactures {product}."


def makes_product(ctx: Context, product: str, passages: list[tuple[str, Evidence]]) -> list[Evidence]:
    """Score each sentence against the claim that the firm makes the product."""
    values = ctx.models.entail_pairs([(text, CLAIM.format(product=product)) for text, _ in passages])
    scored = [s.model_copy(update={"score": round(v, 4)}) for (_, s), v in zip(passages, values, strict=True)]
    return sorted(scored, key=lambda e: (-(e.score or 0), int(e.tier)))


def decide(evidence: list[Evidence], cut: Band) -> tuple[str, str]:
    """Accept, review or reject; tier 3 alone is never enough."""
    strong = [e for e in evidence if int(e.tier) <= 2]
    if not strong:
        return "exclude", "no evidence from an official or company document"
    best = strong[0].score or 0.0
    verdict = cut.decide(best)
    if verdict == "accept":
        return "include", "a company or official document says it makes the product"
    if verdict == "review":
        return "review", "the evidence is unclear"
    return "exclude", "no stored text says that it makes the product"


def bind(record_id: str | None, text: str, source: str, tier: int) -> Evidence:
    """Short quote tied to its source."""
    return Evidence(record_id=record_id, quote=short_quote(text), source_ref=source, tier=SourceTier(tier))


class EvidenceVerifier(BaseAgent):
    manifest = manifest(
        "M05.3",
        "Evidence Verifier",
        "small_model",
        "Peer Firm IndustryScope Chunk RawDocument Observation",
        "Peer",
        "small",
        timeout_s=1800,
    )
    sub_agents = {"Makes-the-product check": makes_product, "Exclusion reason": decide, "Source binder": bind}

    async def run(self, task: Task, ctx: Context) -> Result:
        peers, scope = ctx.read(Peer), ctx.latest(IndustryScope)
        if not peers or scope is None:
            return Result.missing("peers and scope")
        cut = band(ctx.config.load("thresholds"), "makes_product")
        firms = {f.firm_id: f for f in ctx.read(Firm)}
        files = {f.id: f for f in ctx.read(RawDocument)}
        chunks = ctx.read(Chunk)
        chosen_by_hand: dict[str, Observation] = {}
        for o in ctx.read(Observation):
            if o.provenance.method == "manual" and o.company_id is None:
                known = chosen_by_hand.setdefault(o.firm_id, o)
                if (o.variable == "net_sales", o.fiscal_year) > (known.variable == "net_sales", known.fiscal_year):
                    chosen_by_hand[o.firm_id] = o
        out: list[Record] = []
        problems = []
        for peer in [p for p in peers if p.decision == "review" and not p.approved]:
            firm = firms.get(peer.firm_id)
            passages: list[tuple[str, Evidence]] = []
            if firm and firm.description:
                passages.append((firm.description, bind(firm.id, firm.description, firm.source_ref, 2)))
            hits = await asyncio.to_thread(
                search, ctx, chunks, f"manufactures {scope.product}", firm_id=peer.firm_id, top=4
            )
            for chunk, _ in hits:
                file = files.get(chunk.document_id)
                source = f"{file.title or file.origin}, p. {chunk.page}" if file else f"p. {chunk.page}"
                near = [s for s in sentences(chunk.text) if any(w[:5] in s.lower() for w in scope.product.split())]
                passages += [(s, bind(chunk.id, s, source, int(chunk.tier))) for s in near[:3]]
            evidence: list[Evidence] = []
            try:
                evidence = await asyncio.to_thread(makes_product, ctx, scope.product, passages)
                decision, reason = decide(evidence, cut)
            except Unavailable:
                decision, reason = "review", "the text check is not available"
                problems.append(Problem(code="no_model", message="Evidence was not checked", subject=peer.firm_id))
            hand = chosen_by_hand.get(peer.firm_id)
            if hand and not passages:
                source = f"{hand.provenance.source_ref}, {hand.provenance.locator}"
                line = f"{hand.variable.replace('_', ' ')} {hand.value} {hand.unit}, {hand.fiscal_year}"
                evidence = [bind(hand.id, line, source, int(hand.provenance.tier))]
                decision, reason = (
                    "include",
                    "placed in the industry panel by the user; no text was available to check the product",
                )
            out.append(peer.revise(evidence=evidence[:3], decision=decision, reason=reason))
        return Result.of(out, problems)
