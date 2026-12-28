from __future__ import annotations

from app.assurance.accepted import accepted
from app.assurance.writing import ask_for_wording, priority, template_paragraph
from app.contracts import Claim, Paragraph, Peer, Problem, Record, Result, Storyline, Task, Usage, Verdict
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def cross_domain_story(claims: list[Claim], order: list[str], limits: dict[str, int]) -> dict[str, list[Claim]]:
    """Claims of each section, in the storyline's order and length."""
    out = {}
    for section in order:
        mine = priority([c for c in claims if c.section == section and c.claim_type != "caveat"])
        if mine:
            out[section] = mine[: limits.get(section, 6)]
    return out


def open_questions(claims: list[Claim], most: int = 3) -> list[Claim]:
    """Unknowns from the other sections, repeated where confidence is discussed."""
    return priority([c for c in claims if c.claim_type == "caveat" and c.section != "confidence"])[:most]


class Synthesiser(BaseAgent):
    manifest = manifest(
        "M21.4",
        "Synthesiser",
        "llm",
        "Claim Verdict Storyline Peer",
        "Paragraph",
        "qwen",
        token_cap=30000,
        timeout_s=900,
    )
    sub_agents = {
        "Cross-domain story": cross_domain_story,
        "Priority order": priority,
        "Open questions": open_questions,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        claims, story = accepted(ctx.read(Claim), ctx.read(Verdict)), ctx.latest(Storyline)
        if not claims or story is None:
            return Result.missing("verified claims")
        out: list[Record] = []
        problems, usage = [], Usage()
        names = [p.name for p in ctx.read(Peer)]
        for section, chosen in cross_domain_story(claims, story.section_order, story.limits).items():
            out.append(template_paragraph(chosen, section, "section"))
            if len(chosen) < 2:
                continue
            reply = await ask_for_wording(ctx, chosen, names, 900)
            usage = usage.plus(reply.usage)
            if reply.value is None:
                problems.append(Problem(code="qwen_fallback", message=reply.outcome[:200], subject=section))
            else:
                out.append(
                    Paragraph(section=section, purpose="section", sentences=reply.value.sentences, writer="qwen")
                )
        if waiting := open_questions(claims):
            out.append(template_paragraph(waiting, "confidence", "section"))
        return Result(status="ok", records=out, problems=problems, usage=usage)
