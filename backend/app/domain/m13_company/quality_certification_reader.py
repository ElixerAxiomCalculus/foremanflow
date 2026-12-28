from __future__ import annotations

import re

from app.contracts import Fact, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.nlp.passages import passages, seen_documents


def certificates(text: str, patterns: list[str]) -> list[str]:
    return list(dict.fromkeys(re.sub(r"\s+", " ", m[0]) for p in patterns for m in re.finditer(p, text)))


def approvals(text: str, cues: list[str]) -> list[str]:
    return [c for c in cues if c in text.lower()]


def troubles(text: str, cues: list[str]) -> list[str]:
    """Recall and dispute terms, unless the sentence denies them."""
    low = text.lower()
    if re.search(r"\b(no|not|without|nil|never)\b", low):
        return []
    return [c for c in cues if re.search(rf"\b{re.escape(c)}", low)]


class QualityCertificationReader(BaseAgent):
    manifest = manifest("M13.4", "Quality and Certification Reader", "worker", "Chunk RawDocument Peer Fact", "Fact")
    sub_agents = {"Certifications": certificates, "Customer approvals": approvals, "Recalls and disputes": troubles}

    async def run(self, task: Task, ctx: Context) -> Result:
        rules = ctx.config.load("rules/company")
        topics = ("certificate", "approval", "quality_issue")
        done = seen_documents(ctx.read(Fact), topics)
        rows = [p for p in passages(ctx) if p.chunk.document_id not in done]
        if not rows and not done:
            return Result.missing("firm documents")
        out: list[Record] = []
        for p in rows:
            for topic, find, words in zip(
                topics, (certificates, approvals, troubles), ("certificates", "approvals", "troubles"), strict=True
            ):
                for value in find(p.text, rules[words]):
                    out.append(p.fact(topic, value, f"{topic.replace('_', ' ')}: {value}", values={"value": value}))
        return Result.of(out)
