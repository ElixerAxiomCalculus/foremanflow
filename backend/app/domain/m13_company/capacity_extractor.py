from __future__ import annotations

import re

from app.contracts import Fact, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.nlp.passages import passages, seen_documents
from app.nlp.quantities import SCALES

COUNT = re.compile(
    r"(?P<n>\d[\d,]*(?:\.\d+)?)\s*(?P<scale>crore|lakh|million|billion|thousand)?\s*"
    r"(?P<what>bearings|pieces|units|rings|sets|tonnes|tons|mt)\b",
    re.IGNORECASE,
)
PLANTS = re.compile(
    r"\b(\d{1,3}|one|two|three|four|five|six|seven|eight|nine|ten)\s+(?:\w+\s+){0,2}(?:plants|factories|facilities)\b",
    re.I,
)
WORDS = {w: i for i, w in enumerate("one two three four five six seven eight nine ten".split(), start=1)}


def plant_count(text: str) -> int | None:
    m = PLANTS.search(text)
    return (WORDS.get(m[1].lower()) or int(m[1])) if m else None


def installed_capacity(text: str, cues: list[str]) -> tuple[float, str] | None:
    """Quantity and unit near a capacity term, in single units a year."""
    low = text.lower()
    place = min((low.find(c) for c in cues if c in low), default=-1)
    if place < 0:
        return None
    m = COUNT.search(text, max(0, place - 60))
    if not m:
        return None
    unit = "tonnes" if m["what"].lower() in ("tonnes", "tons", "mt") else "pieces"
    return float(m["n"].replace(",", "")) * float(SCALES[(m["scale"] or "").lower()]), unit


def utilisation(text: str, cues: list[str]) -> float | None:
    low = text.lower()
    if not any(c in low for c in cues):
        return None
    m = re.search(r"(\d{1,3}(?:\.\d+)?)\s*(?:%|per cent|percent)", low)
    return float(m[1]) if m and float(m[1]) <= 150 else None


class CapacityExtractor(BaseAgent):
    manifest = manifest("M13.2", "Capacity Extractor", "worker", "Chunk RawDocument Peer Fact", "Fact")
    sub_agents = {"Plants": plant_count, "Installed capacity": installed_capacity, "Utilisation": utilisation}

    async def run(self, task: Task, ctx: Context) -> Result:
        rules = ctx.config.load("rules/company")
        done = seen_documents(ctx.read(Fact), ("capacity", "utilisation", "plants"))
        rows = [p for p in passages(ctx) if p.chunk.document_id not in done]
        if not rows and not done:
            return Result.missing("firm documents")
        out: list[Record] = []
        for p in rows:
            if size := installed_capacity(p.text, rules["capacity_words"]):
                values = {"value": size[0], "unit": size[1]}
                out.append(p.fact("capacity", "installed capacity", "Installed capacity a year", values=values))
            if (used := utilisation(p.text, rules["utilisation_words"])) is not None:
                out.append(
                    p.fact("utilisation", "utilisation", "Capacity utilisation", values={"value": used, "unit": "%"})
                )
            if count := plant_count(p.text):
                out.append(p.fact("plants", "plants", "Number of plants", values={"value": count, "unit": "plants"}))
        return Result.of(out)
