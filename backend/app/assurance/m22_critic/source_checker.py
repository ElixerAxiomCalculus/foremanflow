from __future__ import annotations

import asyncio
import re
from datetime import date
from typing import Any

from app.assurance.accepted import claim_verdict, final_text, paragraph_verdict
from app.contracts import Claim, Fact, Paragraph, Peer, Problem, Record, Result, Task, TechObservation
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.errors import Unavailable
from app.nlp.hub import ModelHub
from app.nlp.slots import SLOT
from app.nlp.thresholds import Band, band


def plain(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def says_it(models: ModelHub, quote: str, claims: list[str], cut: Band) -> bool:
    """The quote must support at least one wording of the claim."""
    return any(cut.decide(s) == "accept" for s in models.entail(quote, claims))


def quote_match(claim: Claim, records: list[Record]) -> str | None:
    """Each quote must be stored word for word in a record the claim cites."""
    stored = [plain(r.quote) for r in records if isinstance(r, Fact | TechObservation) and r.quote]
    stored += [plain(e.quote) for r in records if isinstance(r, Peer) for e in r.evidence]
    if any(not q.strip() or plain(q) not in stored for q in claim.quotes):
        return "quote is not in the cited source"
    return None


def date_check(records: list[Record], today: date, needs_date: bool) -> str | None:
    dates = [r.dated for r in records if isinstance(r, Fact | TechObservation)]
    if any(d and d > today for d in dates):
        return "source is dated in the future"
    return "source has no date" if needs_date and not any(dates) else None


def hypotheses(claim: Claim, spec: dict[str, Any], records: list[Record], classes: dict[str, Any]) -> list[str]:
    if spec["support"] == "event_class":
        kinds = [r.values.get("event_type") for r in records if isinstance(r, Fact)]
        return [c for k in kinds if k in classes for c in classes[k]["claims"]] or [claim.rendered()]
    return [str(t).format(**{n: s.value for n, s in claim.slots.items()}) for t in spec["support"]]


PLAIN = frozenset(
    "a an the and while with of in on at for to by is are its it this that firm company also has have".split()
)


def adds_nothing(sentence: str, claims: list[Claim]) -> bool:
    """True when every content word already stands in the cited templates."""

    def content(text: str) -> set[str]:
        return set(re.findall(r"[a-z]+", SLOT.sub(" ", text).lower())) - PLAIN

    return content(sentence) <= {w for c in claims for w in content(c.text)}


async def paragraph_fault(paragraph: Paragraph, claims: list[Claim], ctx: Context, cut: Band) -> str | None:
    """A reworded sentence must follow from the claims it cites."""
    if paragraph.writer == "template":
        return None
    known = {c.key: c.rendered() for c in claims}
    texts = final_text(paragraph, claims)
    pairs = [
        (" ".join(known[k] for k in s.claim_keys if k in known), text)
        for s, text in zip(paragraph.sentences, texts, strict=True)
        if not adds_nothing(s.text, [c for c in claims if c.key in s.claim_keys])
    ]
    if not pairs:
        return None
    try:
        scores = await asyncio.to_thread(ctx.models.entail_pairs, pairs)
    except Unavailable:
        return "the wording could not be checked"
    weak = [text for (_, text), s in zip(pairs, scores, strict=True) if cut.decide(s) != "accept"]
    return "a sentence says more than its claims" if weak else None


class SourceChecker(BaseAgent):
    manifest = manifest(
        "M22.2",
        "Source Checker",
        "small_model",
        "Claim Verdict Paragraph Fact TechObservation Peer AnalysisResult CoverageReport",
        "Verdict",
        "small",
        timeout_s=900,
    )
    sub_agents = {"Does the source say it?": says_it, "Quote match": quote_match, "Date check": date_check}

    async def run(self, task: Task, ctx: Context) -> Result:
        claims = ctx.read(Claim)
        if not claims:
            return Result.missing("claims")
        cut = band(ctx.config.load("thresholds"), "claim_support")
        templates, classes = ctx.config.load("templates/claims")["templates"], ctx.config.get("rules/events", "classes")
        out: list[Record] = []
        unchecked = 0
        for claim in [c for c in claims if c.round == task.loop and task.step != 12]:
            spec = templates.get(claim.template_id, {})
            records = [r for i in claim.references if (r := ctx.resolve(i))]
            if len(records) < len(set(claim.references)):
                out.append(claim_verdict(claim, "M22.2", "a cited record is missing", task.loop, drop=True))
                continue
            reason = quote_match(claim, records) or date_check(records, ctx.clock.today(), "date" in claim.slots)
            if spec.get("support") and not claim.quotes:
                reason = "no quoted source"
            if reason is None and spec.get("support"):
                try:
                    held = await asyncio.to_thread(
                        says_it, ctx.models, claim.quotes[0], hypotheses(claim, spec, records, classes), cut
                    )
                    reason = None if held else "the quoted source does not support the claim"
                except Unavailable:
                    reason, unchecked = "the source could not be checked", unchecked + 1
            out.append(claim_verdict(claim, "M22.2", reason, task.loop, drop=reason is not None))
        for paragraph in [p for p in ctx.read(Paragraph) if p.status == "draft"]:
            out.append(paragraph_verdict(paragraph, "M22.2", await paragraph_fault(paragraph, claims, ctx, cut)))
        problems = [Problem(code="no_model", message=f"{unchecked} claims could not be checked")] if unchecked else []
        return Result.of(out, problems)
