from __future__ import annotations

import re

from app.contracts import Fact, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.nlp.passages import passages, seen_documents


def standards_in(text: str, pattern: str) -> list[str]:
    return list(dict.fromkeys(re.sub(r"\s+", " ", m[0]) for m in re.finditer(pattern, text)))


def states_compliance(text: str) -> bool:
    low = text.lower()
    denied = re.search(r"\b(not|no longer|without)\b", low)
    return bool(re.search(r"\b(complies|comply|conform|certified|according to|as per|meets)\w*", low)) and not denied


def upcoming_change(text: str, cues: list[str]) -> bool:
    return any(c in text.lower() for c in cues)


class StandardsAgent(BaseAgent):
    manifest = manifest("M14.6", "Standards Agent", "worker", "Chunk RawDocument Peer Fact", "Fact")
    sub_agents = {
        "Standards list": standards_in,
        "Compliance evidence": states_compliance,
        "Upcoming changes": upcoming_change,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        rules = ctx.config.load("rules/technology")
        done = seen_documents(ctx.read(Fact), ("standard",))
        rows = [p for p in passages(ctx, firms=False) if p.chunk.document_id not in done]
        if not rows and not done:
            return Result.missing("stored text")
        out: list[Record] = []
        for p in rows:
            for name in standards_in(p.text, rules["standards"]):
                values = {
                    "complies": states_compliance(p.text),
                    "change_expected": upcoming_change(p.text, rules["upcoming"]),
                }
                state = "states that it follows" if values["complies"] else "names"
                out.append(p.fact("standard", name, f"The text {state} {name}", values=values))
        return Result.of(out)
