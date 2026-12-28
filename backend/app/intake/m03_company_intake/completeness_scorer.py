from __future__ import annotations

from typing import Any

import networkx as nx

from app.contracts import CompanyProfile, CompletenessReport, Result, StageDecision, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.intake.m03_company_intake.form import fields, filled


def missing_required(have: set[str], form: dict[str, Any], stage: str) -> list[str]:
    return [f for f in form["stages"][stage]["required"] if f not in have]


def unlocked(have: set[str], form: dict[str, Any]) -> tuple[list[str], dict[str, list[str]]]:
    """Analyses whose fields are all present, and what the others still need."""
    graph: nx.DiGraph = nx.DiGraph()
    for analysis, needs in form["unlocks"].items():
        graph.add_edges_from((need, analysis) for need in needs)
    waiting = {a: sorted(set(graph.predecessors(a)) - have) for a in form["unlocks"]}
    return sorted(a for a, w in waiting.items() if not w), {a: w for a, w in waiting.items() if w}


def missing_note(missing: list[str], form: dict[str, Any]) -> str:
    if not missing:
        return "All required fields are filled."
    labels = [fields(form)[f]["label"].lower() for f in missing]
    return "Still needed: " + ", ".join(labels) + "."


def coverage(have: set[str], form: dict[str, Any]) -> float:
    weights = {f: float(form["weights"].get(f, 1)) for f in fields(form)}
    return round(sum(w for f, w in weights.items() if f in have) / sum(weights.values()), 4)


class CompletenessScorer(BaseAgent):
    manifest = manifest("M03.5", "Completeness Scorer", "worker", "CompanyProfile StageDecision", "CompletenessReport")
    sub_agents = {
        "Required fields": missing_required,
        "Which analyses unlock": unlocked,
        "Missing-data note": missing_note,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        profile, decision = ctx.latest(CompanyProfile), ctx.latest(StageDecision)
        if profile is None:
            return Result.missing("company profile")
        form = ctx.config.load("intake")
        have = filled(profile)
        missing = missing_required(have, form, decision.stage if decision else profile.stage)
        ready, locked = unlocked(have, form)
        report = CompletenessReport(
            score=coverage(have, form),
            missing_required=missing,
            unlocked=ready,
            locked=locked,
            note=missing_note(missing, form),
        )
        return Result.of([report])
