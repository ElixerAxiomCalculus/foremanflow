from __future__ import annotations

import asyncio
import re
from collections import defaultdict
from collections.abc import Mapping
from itertools import combinations
from typing import Any

from app.assurance.accepted import claim_verdict, final_text, paragraph_verdict
from app.contracts import Claim, Paragraph, Problem, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.errors import Unavailable
from app.nlp.hub import ModelHub
from app.nlp.thresholds import Band, band

NEGATIVE = re.compile(r"\b(not|no|none|neither|nor|without|cannot|never|nobody)\b|n't\b", re.IGNORECASE)


def topic_of(claim: Claim, templates: Mapping[str, Any]) -> tuple[str, str]:
    """What a claim is about: its subject and the line, ratio or capability it names."""
    subject = templates.get(claim.template_id, {}).get("subject", claim.template_id)
    named = [claim.slots[n].value for n in ("label", "capability", "firm", "lever") if n in claim.slots]
    return subject, "/".join(named)


def section_conflicts(claims: list[Claim], table: Mapping[str, Any]) -> dict[str, str]:
    """Claims about one subject that cannot both hold."""
    groups: dict[tuple[str, str], list[Claim]] = defaultdict(list)
    for c in claims:
        groups[topic_of(c, table["templates"])].append(c)
    out: dict[str, str] = {}
    for members in groups.values():
        for a, b in combinations(members, 2):
            clash = any(
                a.template_id in g and b.template_id in g and a.template_id != b.template_id for g in table["excludes"]
            )
            shared = [
                n
                for n in a.slots
                if a.template_id == b.template_id and n in b.slots and a.slots[n].path == b.slots[n].path
            ]
            differ = any(
                a.slots[n].value != b.slots[n].value for n in shared if a.slots[n].record_id == b.slots[n].record_id
            )
            if clash or differ:
                out[a.id] = f"contradicts {b.key}"
                out[b.id] = f"contradicts {a.key}"
    return out


def unit_conflicts(claims: list[Claim]) -> dict[str, str]:
    """One figure in two units, or money in more than one currency or scale."""
    out: dict[str, str] = {}
    places: dict[tuple[str, str], tuple[str, str]] = {}
    units: dict[str, list[str]] = defaultdict(list)
    for c in claims:
        for ref in c.slots.values():
            first = places.setdefault((ref.record_id, ref.path), (ref.format, c.key))
            if first[0] != ref.format:
                out[c.id] = f"unit differs from {first[1]}"
            if ref.format == "money":
                units[re.sub(r"[-\d.,]", "", ref.value).strip()].append(c.id)
    if len(units) > 1:
        usual = max(units, key=lambda u: len(units[u]))
        out |= {i: "money is not in the report's unit" for u, ids in units.items() if u != usual for i in ids}
    return out


def duplicates(claims: list[Claim]) -> dict[str, str]:
    seen: dict[str, str] = {}
    out = {}
    for c in claims:
        first = seen.setdefault(c.rendered().lower(), c.key)
        if first != c.key:
            out[c.id] = f"repeats {first}"
    return out


def contradicted(models: ModelHub, pairs: list[tuple[str, str]], cut: Band) -> list[bool]:
    """Model test on sourced sentences: does one deny the other?"""
    scores = models.entail_pairs([(a, f"It is not true that {b[0].lower()}{b[1:]}") for a, b in pairs])
    return [cut.decide(s) == "accept" for s in scores]


def flipped(sentence: str, sources: list[str]) -> bool:
    """A denial that appears on only one side."""
    return bool(NEGATIVE.search(sentence)) != any(NEGATIVE.search(s) for s in sources)


class ConsistencyChecker(BaseAgent):
    manifest = manifest(
        "M22.4", "Consistency Checker", "small_model", "Claim Verdict Paragraph", "Verdict", "small", timeout_s=900
    )
    sub_agents = {
        "Section conflicts": section_conflicts,
        "Unit conflicts": unit_conflicts,
        "Duplicate claims": duplicates,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        everything = ctx.read(Claim)
        if not everything:
            return Result.missing("claims")
        table = ctx.config.load("templates/claims")
        newest: dict[str, Claim] = {c.key: c for c in sorted(everything, key=lambda c: c.round)}
        claims = list(newest.values())
        conflicts, repeated = section_conflicts(claims, table) | unit_conflicts(claims), duplicates(claims)
        problems = []
        sourced = [c for c in claims if c.quotes and c.id not in conflicts]
        groups: dict[tuple[str, str], list[Claim]] = defaultdict(list)
        for c in sourced:
            groups[topic_of(c, table["templates"])].append(c)
        pairs = [(a, b) for g in groups.values() for a, b in combinations(g, 2)]
        if pairs and task.step != 12:
            cut = band(ctx.config.load("thresholds"), "contradiction")
            try:
                hits = await asyncio.to_thread(
                    contradicted, ctx.models, [(a.quotes[0], b.quotes[0]) for a, b in pairs], cut
                )
                for (a, b), hit in zip(pairs, hits, strict=True):
                    if hit:
                        conflicts |= {a.id: f"source contradicts {b.key}", b.id: f"source contradicts {a.key}"}
            except Unavailable:
                problems.append(Problem(code="no_model", message="Sourced claims were compared by rules only"))
        out: list[Record] = []
        for claim in [c for c in claims if c.round == task.loop and task.step != 12]:
            reason = conflicts.get(claim.id) or repeated.get(claim.id)
            out.append(claim_verdict(claim, "M22.4", reason, task.loop, drop=claim.id in repeated))
        known = {c.key: c.rendered() for c in claims}
        for paragraph in [p for p in ctx.read(Paragraph) if p.status == "draft"]:
            fault = None
            if paragraph.writer != "template":
                texts = zip(paragraph.sentences, final_text(paragraph, claims), strict=True)
                if any(flipped(text, [known[k] for k in s.claim_keys if k in known]) for s, text in texts):
                    fault = "sentence denies its claim"
            out.append(paragraph_verdict(paragraph, "M22.4", fault))
        return Result.of(out, problems)
