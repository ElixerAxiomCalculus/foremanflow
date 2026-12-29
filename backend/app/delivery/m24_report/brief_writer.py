from __future__ import annotations

from app.assurance.accepted import accepted
from app.assurance.writing import ask_for_wording, priority, template_paragraph
from app.contracts import Claim, Paragraph, Peer, Problem, Record, Result, Storyline, Task, Verdict
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def first_three_actions(claims: list[Claim]) -> list[Claim]:
    """The levers of the costs that stand out; without one, the levers in their ranked order."""
    levers = [c for c in claims if c.template_id.startswith("lever_")]
    apart = ("main_difference", "main_difference_only", "also_different")
    names = {c.slots["label"].value.lower() for c in claims if c.template_id in apart}
    own = [c for c in levers if "label" in c.slots and c.slots["label"].value.lower() in names]
    return (own or levers)[:3]


def main_caveat(claims: list[Claim]) -> Claim | None:
    caveats = priority([c for c in claims if c.claim_type == "caveat"])
    return caveats[0] if caveats else None


def one_page_brief(claims: list[Claim], headline: str | None, limit: int) -> list[Claim]:
    """Headline, strongest claims, three places to look and the main caveat."""
    actions, caveat = first_three_actions(claims), main_caveat(claims)
    lead = [c for c in claims if c.key == headline]
    room = max(0, limit - len(lead) - len(actions) - (caveat is not None))
    rest = [c for c in priority(claims) if c not in lead and c not in actions and c.claim_type != "caveat"][:room]
    rest.sort(key=lambda c: ("position", "gaps").index(c.section) if c.section in ("position", "gaps") else 2)
    return [*lead, *rest, *actions, *([caveat] if caveat and caveat not in lead else [])]


class BriefWriter(BaseAgent):
    manifest = manifest(
        "M24.3",
        "Brief Writer",
        "llm",
        "Claim Verdict Storyline Peer",
        "Paragraph",
        "qwen",
        token_cap=9000,
        timeout_s=300,
    )
    sub_agents = {
        "One-page brief": one_page_brief,
        "First three actions": first_three_actions,
        "Main caveat": main_caveat,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        claims, story = accepted(ctx.read(Claim), ctx.read(Verdict)), ctx.latest(Storyline)
        if not claims:
            return Result.missing("verified claims")
        chosen = one_page_brief(claims, story.headline_key if story else None, ctx.config.get("report", "brief_claims"))
        out: list[Record] = [template_paragraph(chosen, "position", "brief")]
        reply = await ask_for_wording(ctx, chosen, [p.name for p in ctx.read(Peer)], 1100)
        problems = []
        if reply.value is None:
            problems.append(Problem(code="qwen_fallback", message=reply.outcome[:200], subject="brief"))
        else:
            out.append(Paragraph(section="position", purpose="brief", sentences=reply.value.sentences, writer="qwen"))
        return Result(status="ok", records=out, problems=problems, usage=reply.usage)
