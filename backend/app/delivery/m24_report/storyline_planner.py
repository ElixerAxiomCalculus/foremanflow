from __future__ import annotations

from app.assurance.accepted import accepted
from app.assurance.writing import WEIGHT, priority
from app.contracts import Claim, Result, Storyline, Task, Verdict
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def headline(claims: list[Claim]) -> str | None:
    """The main difference from the peers leads, then the strongest position claim, then any claim."""
    main = [c for c in claims if c.template_id.startswith("main_difference")]
    first = (
        main
        or priority([c for c in claims if c.section == "position"])
        or priority([c for c in claims if c.claim_type != "caveat"])
    )
    return first[0].key if first else None


def section_order(claims: list[Claim], sections: list[str]) -> list[str]:
    """Position first, confidence last, the rest by value at stake and certainty."""
    middle = [s for s in sections if s not in ("position", "confidence", "evidence")]
    worth = {s: sum(c.value_at_stake * WEIGHT[c.certainty] for c in claims if c.section == s) for s in middle}
    return ["position", *sorted(middle, key=lambda s: (-worth[s], sections.index(s))), "confidence"]


def length_limit(claims: list[Claim], limits: dict[str, int]) -> dict[str, int]:
    return {s: min(n, sum(c.section == s for c in claims)) for s, n in limits.items()}


class StorylinePlanner(BaseAgent):
    manifest = manifest("M24.1", "Storyline Planner", "worker", "Claim Verdict", "Storyline")
    sub_agents = {"Headline": headline, "Section order": section_order, "Length limit": length_limit}

    async def run(self, task: Task, ctx: Context) -> Result:
        claims = accepted(ctx.read(Claim), ctx.read(Verdict))
        table, missing = ctx.config.load("report"), ctx.config.load("templates/claims")["sections_missing"]
        have = {c.section for c in claims}
        return Result.of(
            [
                Storyline(
                    headline_key=headline(claims),
                    section_order=section_order(claims, list(table["sections"])),
                    limits=length_limit(claims, table["limits"]),
                    missing={s: t for s, t in missing.items() if s not in have},
                )
            ]
        )
