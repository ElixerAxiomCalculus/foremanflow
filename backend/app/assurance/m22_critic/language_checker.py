from __future__ import annotations

import re
from typing import Any

from app.assurance.accepted import claim_verdict, paragraph_verdict
from app.contracts import Claim, Paragraph, Peer, Record, Result, SlotRef, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.nlp.formatting import lookup
from app.nlp.slots import SLOT, check_sentences

Lexicon = dict[str, list[str]]


def first_hit(text: str, patterns: list[str]) -> str | None:
    for pattern in patterns:
        if m := re.search(rf"\b(?:{pattern})\b", text, re.IGNORECASE):
            return m[0]
    return None


def causal_words(text: str, lexicon: Lexicon) -> str | None:
    hit = first_hit(text, lexicon["causal"])
    return f"causal wording: {hit}" if hit else None


def promise_words(text: str, lexicon: Lexicon) -> str | None:
    for group in ("promise", "forecast", "certainty"):
        if hit := first_hit(text, lexicon[group]):
            return f"{group} wording: {hit}"
    return None


def certainty_fits(claim: Claim, records: dict[str, Record]) -> str | None:
    """High certainty needs an interval that stays on one side."""
    if claim.certainty != "high" or not {"low", "high"} <= claim.slots.keys():
        return None
    try:
        low, high = (float(lookup(records[claim.slots[n].record_id], claim.slots[n].path)) for n in ("low", "high"))
    except (KeyError, IndexError, ValueError, TypeError):
        return None
    edge = 1.0 if claim.slots["low"].format == "ratio" else 0.0
    return "certainty is higher than the interval allows" if low <= edge <= high else None


def spoken(claim: Claim) -> str:
    """The sentence without firm names, which may hold any word."""

    def value(m: re.Match[str]) -> str:
        ref: SlotRef | None = claim.slots.get(m[2])
        return " " if ref is None or m[2] == "firm" else ref.value

    return SLOT.sub(value, claim.text)


class LanguageChecker(BaseAgent):
    manifest = manifest(
        "M22.3",
        "Language Checker",
        "worker",
        "Claim Verdict Paragraph Peer AnalysisResult Fact TechObservation CoverageReport",
        "Verdict",
    )
    sub_agents = {
        "Causal words": causal_words,
        "Certainty versus interval": certainty_fits,
        "Promise words": promise_words,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        claims = ctx.read(Claim)
        if not claims:
            return Result.missing("claims")
        lexicon: dict[str, Any] = ctx.config.load("lexicons/wording")
        out: list[Record] = []
        for claim in [c for c in claims if c.round == task.loop and task.step != 12]:
            records = {s.record_id: r for s in claim.slots.values() if (r := ctx.resolve(s.record_id))}
            text = spoken(claim)
            reason = causal_words(text, lexicon) or promise_words(text, lexicon) or certainty_fits(claim, records)
            out.append(claim_verdict(claim, "M22.3", reason, task.loop))
        names = [p.name for p in ctx.read(Peer)]
        for paragraph in [p for p in ctx.read(Paragraph) if p.status == "draft"]:
            reason = (
                None if paragraph.writer == "template" else check_sentences(paragraph.sentences, claims, lexicon, names)
            )
            for sentence in paragraph.sentences:
                text = SLOT.sub(" ", sentence.text)
                reason = reason or causal_words(text, lexicon) or promise_words(text, lexicon)
            out.append(paragraph_verdict(paragraph, "M22.3", reason))
        return Result.of(out)
