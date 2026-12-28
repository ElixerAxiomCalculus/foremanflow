from __future__ import annotations

import json
from typing import Any

import pymannkendall

from app.analysis.textrank import key_phrases
from app.contracts import Fact, Problem, RawDocument, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.repository.vault import read_raw


def yearly_counts(reply: dict[str, Any], last_full_year: int) -> dict[int, int]:
    """Papers a year, without the running year."""
    rows = {int(r["key"]): int(r["count"]) for r in reply.get("group_by", []) if str(r["key"]).isdigit()}
    return {y: rows[y] for y in sorted(rows) if y <= last_full_year}


def topic_trend(counts: dict[int, int]) -> dict[str, Any]:
    """Mann-Kendall test over the last ten years."""
    values = [counts[y] for y in sorted(counts)][-10:]
    if len(values) < 5:
        return {"trend": "too few years", "p_value": None}
    r = pymannkendall.original_test(values)
    return {"trend": r.trend, "p_value": float(r.p), "slope": float(r.slope)}


def method_words(reply: dict[str, Any]) -> list[str]:
    """Main terms of the returned titles, when titles were asked for."""
    return key_phrases([r.get("display_name") or r.get("title") or "" for r in reply.get("results", [])])


class ResearchPaperAgent(BaseAgent):
    manifest = manifest("M14.3", "Research Paper Agent", "engine", "RawDocument Fact", "Fact")
    sub_agents = {"Paper search": yearly_counts, "Topic trend": topic_trend, "Method summary": method_words}

    async def run(self, task: Task, ctx: Context) -> Result:
        files = [f for f in ctx.read(RawDocument) if f.doc_type == "papers"]
        if not files:
            return Result.missing("paper files")
        done = {f.document_id for f in ctx.read(Fact) if f.topic == "papers"}
        out: list[Record] = []
        problems = []
        for file in [f for f in files if f.id not in done]:
            try:
                reply = json.loads(read_raw(ctx.settings, file.sha256))
            except ValueError:
                problems.append(Problem(code="unreadable", message="The paper file is not valid", subject=file.id))
                continue
            counts = yearly_counts(reply, ctx.clock.today().year - 1)
            trend = topic_trend(counts)
            values = {"counts": {str(k): v for k, v in counts.items()}, **trend, "terms": method_words(reply)}
            out.append(
                Fact(
                    subject=file.title or "papers",
                    topic="papers",
                    statement=f"Papers a year: {trend['trend']}",
                    quote="",
                    source_ref="OpenAlex",
                    document_id=file.id,
                    tier=file.tier,
                    dated=file.fetched_at.date(),
                    values=values,
                )
            )
        return Result.of(out, problems)
