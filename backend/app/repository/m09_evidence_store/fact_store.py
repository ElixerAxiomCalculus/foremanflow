from __future__ import annotations

from app.contracts import ControlNote, Fact, ParsedDocument, Problem, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def is_complete(fact: Fact) -> bool:
    return bool(fact.subject and fact.statement and fact.source_ref)


def quote_in_text(fact: Fact, text: str) -> bool:
    """The quote must appear in the source, ignoring line breaks."""
    return " ".join(fact.quote.split()) in " ".join(text.split())


def tier_counts(facts: list[Fact]) -> dict[str, int]:
    return {str(t): sum(int(f.tier) == t for f in facts) for t in (1, 2, 3)}


class FactStore(BaseAgent):
    manifest = manifest("M09.3", "Fact Store", "worker", "Fact ParsedDocument", "ControlNote")
    sub_agents = {"Text facts": is_complete, "Evidence quote": quote_in_text, "Source tier": tier_counts}

    async def run(self, task: Task, ctx: Context) -> Result:
        facts = ctx.read(Fact)
        if not facts:
            return Result.missing("facts")
        texts = {d.document_id: "\n".join(p.text for p in d.pages) for d in ctx.read(ParsedDocument)}
        unsupported = [
            f.id
            for f in facts
            if not is_complete(f) or (f.document_id in texts and f.quote and not quote_in_text(f, texts[f.document_id]))
        ]
        values = {"facts": len(facts), "tiers": tier_counts(facts), "unsupported": unsupported}
        problems = [Problem(code="facts", message=f"{len(unsupported)} facts lack a quote")] if unsupported else []
        return Result.of([ControlNote(agent_id="M09.3", topic="facts", values=values)], problems)
