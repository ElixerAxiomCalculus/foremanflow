from __future__ import annotations

import asyncio
from collections import Counter
from typing import Any

from app.contracts import (
    CompanyProfile,
    Fact,
    IndustryScope,
    Problem,
    Record,
    Result,
    SourceTier,
    Task,
    TechObservation,
)
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.errors import Unavailable
from app.domain.industry import is_bearings
from app.nlp.hub import ModelHub
from app.nlp.passages import Passage, passages
from app.nlp.text import short_quote
from app.nlp.thresholds import Band, band

MACHINES = ("raceway_super_finishing", "inline_inspection")
MATERIALS = ("ceramic_hybrid_balls", "seals_and_coatings", "heat_treatment")


def term_hits(rows: list[Passage], capability: dict[str, Any]) -> list[Passage]:
    return [p for p in rows if term_in(p.text, capability)]


def machines(rows: list[Passage], capabilities: list[dict[str, Any]]) -> dict[str, list[Passage]]:
    return {c["id"]: term_hits(rows, c) for c in capabilities if c["id"] in MACHINES}


def materials(rows: list[Passage], capabilities: list[dict[str, Any]]) -> dict[str, list[Passage]]:
    return {c["id"]: term_hits(rows, c) for c in capabilities if c["id"] in MATERIALS}


def digital(rows: list[Passage], capabilities: list[dict[str, Any]]) -> dict[str, list[Passage]]:
    return {c["id"]: term_hits(rows, c) for c in capabilities if c["id"] not in MACHINES + MATERIALS}


def term_in(text: str, capability: dict[str, Any]) -> str | None:
    """Words the text itself uses for this capability."""
    low = text.lower()
    return next((t for t in (capability["name"], *capability["terms"]) if t in low), None)


def level_of(models: ModelHub, text: str, name: str, rules: dict[str, Any], cut: Band) -> tuple[int, float] | None:
    """Highest supported level; plain use without a scope counts as limited use."""
    claims = [[rules["base_claim"]], *(rules["level_claims"][i] for i in range(5))]
    scores = iter(models.entail(text, [c.format(name=name) for group in claims for c in group]))
    base, *levels = [max(next(scores) for _ in group) for group in claims]
    if cut.decide(levels[0]) == "accept":
        return 0, levels[0]
    for level in (4, 3):
        if cut.decide(levels[level]) == "accept" and cut.decide(base) != "reject":
            return level, levels[level]
    if cut.decide(levels[1]) == "accept" and levels[1] > base:
        return 1, levels[1]
    return (2, base) if cut.decide(base) == "accept" else None


def within(hits: list[Passage], limit: int) -> tuple[list[Passage], set[str]]:
    """The first passages of each document, and the documents that hold more."""
    count: Counter[str] = Counter()
    kept = []
    for p in hits:
        count[p.chunk.document_id] += 1
        if count[p.chunk.document_id] <= limit:
            kept.append(p)
    return kept, {d for d, n in count.items() if n > limit}


class ProcessTechnologyAgent(BaseAgent):
    manifest = manifest(
        "M14.5",
        "Process Technology Agent",
        "small_model",
        "Chunk RawDocument Peer Fact CompanyProfile IndustryScope TechObservation",
        "TechObservation",
        "small",
        timeout_s=1800,
    )
    sub_agents = {
        "Machines and automation": machines,
        "Materials and coatings": materials,
        "Digital and quality systems": digital,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        if not is_bearings(ctx.latest(IndustryScope)):
            return Result.missing("capability list for this industry")
        rules, capabilities = ctx.config.load("rules/technology"), ctx.config.load("taxonomy/bearings")["capabilities"]
        cut = band(ctx.config.load("thresholds"), "capability")
        known = {(o.firm_id, o.capability, o.document_id, o.level) for o in ctx.read(TechObservation)}
        rows = passages(ctx)
        out: list[Record] = []
        problems = []
        listed = {c["id"]: c for c in capabilities}
        limit = ctx.config.load("thresholds")["documents"]["passages_per_technology"]
        for group in (machines, materials, digital):
            for key, hits in group(rows, capabilities).items():
                kept, longer = within(hits, limit)
                for document in sorted(longer):
                    note = f"{listed[key]['name']}: only the first {limit} passages were read"
                    problems.append(Problem(code="long_document", message=note, subject=document))
                for p in kept:
                    try:
                        name = term_in(p.text, listed[key]) or listed[key]["name"]
                        found = await asyncio.to_thread(level_of, ctx.models, p.text, name, rules, cut)
                    except Unavailable:
                        problems = [Problem(code="no_model", message="Capability levels were not read")]
                        continue
                    if found:
                        out.append(
                            TechObservation(
                                firm_id=p.chunk.firm_id or "",
                                capability=key,
                                level=found[0],
                                score=round(found[1], 4),
                                quote=short_quote(p.text),
                                source_ref=p.source,
                                document_id=p.chunk.document_id,
                                dated=p.file.published if p.file else None,
                                tier=p.chunk.tier,
                                company_id=p.chunk.company_id,
                            )
                        )
        for f in [f for f in ctx.read(Fact) if f.topic == "patent" and f.firm_id]:
            for c in capabilities:
                in_class = any(code.startswith(tuple(c["cpc"])) for code in f.values.get("classes", []))
                if in_class or any(t in f.statement.lower() for t in c["terms"]):
                    out.append(
                        TechObservation(
                            firm_id=f.firm_id or "",
                            capability=c["id"],
                            level=rules["patent_level"],
                            quote=f.quote,
                            source_ref=f.source_ref,
                            document_id=f.document_id,
                            dated=f.dated,
                            tier=f.tier,
                            company_id=f.company_id,
                        )
                    )
        fresh = [
            o
            for o in out
            if isinstance(o, TechObservation) and (o.firm_id, o.capability, o.document_id, o.level) not in known
        ]
        return Result.of([*fresh, *stated_by_company(ctx.profile(), capabilities)], problems)


def stated_by_company(profile: CompanyProfile | None, capabilities: list[dict[str, Any]]) -> list[Record]:
    """Levels the founder gave, and processes the founder listed."""
    if profile is None:
        return []
    out: list[Record] = []
    for c in capabilities:
        level = profile.technology.get(c["id"])
        quote = f"The company states level {level}" if level is not None else None
        if level is None and any(t in p.lower() or p.lower() in t for t in c["terms"] for p in profile.processes):
            level, quote = 2, f"The company lists {c['name']} among its processes"
        if level is not None:
            out.append(
                TechObservation(
                    firm_id="company",
                    capability=c["id"],
                    level=level,
                    quote=quote,
                    tier=SourceTier.DOCUMENT,
                    source_ref="stated by the company",
                    company_id=profile.company_id,
                )
            )
    return out
