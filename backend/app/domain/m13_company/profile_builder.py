from __future__ import annotations

import asyncio
import re
from collections import defaultdict

from app.contracts import Fact, Problem, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.errors import Unavailable
from app.nlp.hub import ModelHub
from app.nlp.passages import Passage, passages, seen_documents

MAKES = re.compile(r"\b(manufactur|produc|make|makes|supplier of|segment)", re.IGNORECASE)
PLACE = re.compile(r"\b(plant|factory|factories|facility|facilities|located|works|headquarter)", re.IGNORECASE)


def products_of(models: ModelHub, text: str) -> list[str]:
    return [e.text for e in models.entities(text, ["product"], 0.5)] if MAKES.search(text) else []


def places_of(models: ModelHub, text: str) -> list[str]:
    return [e.text for e in models.entities(text, ["city", "country"], 0.5)] if PLACE.search(text) else []


def age_and_owner(text: str, founded: str, owner: str) -> dict[str, str]:
    """Founding year and parent, from fixed patterns."""
    out = {}
    if m := re.search(founded, text, re.IGNORECASE):
        out["founded"] = m[1]
    if m := re.search(owner, text):
        out["parent"] = m[1].strip(" .")
    return out


class ProfileBuilder(BaseAgent):
    manifest = manifest(
        "M13.1", "Profile Builder", "small_model", "Chunk RawDocument Peer Fact", "Fact", "small", timeout_s=1800
    )
    sub_agents = {"Products and segments": products_of, "Locations": places_of, "Age and ownership": age_and_owner}

    async def run(self, task: Task, ctx: Context) -> Result:
        rules = ctx.config.load("rules/company")
        done = seen_documents(ctx.read(Fact), ("product", "location", "founded", "parent"))
        rows = [p for p in passages(ctx) if p.chunk.document_id not in done]
        if not rows and not done:
            return Result.missing("firm documents")
        found: dict[tuple[str, str, str], list[Passage]] = defaultdict(list)
        problems = []
        for p in rows:
            for topic, value in age_and_owner(p.text, rules["founded"], rules["owner"]).items():
                found[(p.chunk.firm_id or "", topic, value)].append(p)
        try:
            for p in rows:
                for topic, find in (("product", products_of), ("location", places_of)):
                    for value in await asyncio.to_thread(find, ctx.models, p.text):
                        found[(p.chunk.firm_id or "", topic, value.lower() if topic == "product" else value)].append(p)
        except Unavailable:
            problems.append(Problem(code="no_model", message="Products and places were not read"))
        out: list[Record] = []
        for (_, topic, value), where in sorted(found.items()):
            sources = {p.chunk.document_id for p in where}
            # Two documents that agree raise the confidence.
            out.append(
                where[0].fact(
                    topic,
                    value,
                    f"{topic}: {value}",
                    confidence=0.9 if len(sources) > 1 else 0.7,
                    values={"value": value, "sources": len(sources)},
                )
            )
        return Result.of(out, problems)
