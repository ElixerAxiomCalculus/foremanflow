from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.contracts import Claim, Paragraph, Sentence, Strict
from app.core.context import Context
from app.core.prompting import claim_part
from app.core.qwen import Reply
from app.nlp.slots import SLOT, check_sentences

WEIGHT = {"high": 1.0, "medium": 0.7, "low": 0.4}


class Draft(Strict):
    """What the model must return."""

    sentences: list[Sentence] = Field(max_length=10)


def priority(claims: list[Claim]) -> list[Claim]:
    """Value at stake times certainty; ties keep claim order."""
    return sorted(claims, key=lambda c: (-c.value_at_stake * WEIGHT[c.certainty], int(c.key[1:])))


def template_paragraph(claims: list[Claim], section: str, purpose: Literal["section", "brief", "answer"]) -> Paragraph:
    sentences = [Sentence(text=c.text, claim_keys=[c.key]) for c in claims]
    return Paragraph(section=section, purpose=purpose, sentences=sentences, writer="template")


def complete(sentences: list[Sentence], claims: list[Claim]) -> str | None:
    """Every claim must appear with all of its slots."""
    order = [(k, n) for s in sentences for k, n in SLOT.findall(s.text)]
    used = set(order)
    cited = {k for s in sentences for k in s.claim_keys}
    for claim in claims:
        if claim.key not in cited:
            return f"claim {claim.key} is missing"
        for name in claim.slots:
            if (claim.key, name) not in used:
                return f"slot {{{claim.key}.{name}}} is missing"
        # Two swapped figures would keep every slot and still say something false.
        wanted = [n for _, n in SLOT.findall(claim.text)]
        if [n for k, n in order if k == claim.key] != wanted:
            shown = ", ".join(f"{{{claim.key}.{n}}}" for n in wanted)
            return f"slots of {claim.key} are not in the order of its template, which is {shown}"
    return None


async def ask_for_wording(
    ctx: Context,
    claims: list[Claim],
    names: list[str],
    num_predict: int,
    schema: type[BaseModel] = Draft,
    extra: list[Any] | None = None,
    need_all: bool = True,
) -> Reply[Any]:
    """Model wording that already passes the text checks, or an empty reply."""
    templates = ctx.config.load("templates/claims")["templates"]
    lexicon = ctx.config.load("lexicons/wording")
    parts = [*(extra or []), *(claim_part(c, templates) for c in claims)]

    def check(draft: Any) -> str | None:
        if not need_all and draft.not_in_report:
            return None
        return check_sentences(draft.sentences, claims, lexicon, names) or (
            complete(draft.sentences, claims) if need_all else None
        )

    reply = await ctx.qwen.ask(ctx.manifest, schema, parts, check, num_predict=num_predict)
    draft: Any = reply.value
    if draft is not None:
        draft.sentences = once(draft.sentences)
    return reply


def once(sentences: list[Sentence]) -> list[Sentence]:
    """A small model sometimes writes the same sentence again."""
    seen: dict[str, Sentence] = {}
    for s in sentences:
        seen.setdefault(" ".join(s.text.lower().split()), s)
    return list(seen.values())
