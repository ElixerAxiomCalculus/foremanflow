from __future__ import annotations

from typing import Any

import networkx as nx
from pydantic import BaseModel, Field

from app.contracts import (
    CompanyProfile,
    CompletenessReport,
    JobPlan,
    Problem,
    Result,
    StageDecision,
    Task,
    Usage,
)
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.prompting import ChoicePart


class PlanChoice(BaseModel):
    chosen: list[str] = Field(max_length=40)


def build_graph(step: dict[str, Any]) -> nx.DiGraph:
    """Dependency graph of one step."""
    graph: nx.DiGraph = nx.DiGraph()
    for key, needs in step["agents"].items():
        graph.add_node(key)
        graph.add_edges_from((need, key) for need in needs or [])
    if not nx.is_directed_acyclic_graph(graph):
        raise ValueError("step has a dependency cycle")
    return graph


def resolve_waves(graph: nx.DiGraph) -> list[list[str]]:
    """Agents that can run together, in topological order."""
    return [sorted(wave) for wave in nx.topological_generations(graph)]


def estimate_cost(steps: dict[int, list[list[str]]], seconds: dict[str, float]) -> float:
    default = seconds["default"]
    return sum(max(seconds.get(a, default) for a in wave) for waves in steps.values() for wave in waves if wave)


def full_plan(pipeline: dict[str, Any]) -> dict[int, list[list[str]]]:
    return {int(n): resolve_waves(build_graph(step)) for n, step in pipeline["steps"].items()}


def without(steps: dict[int, list[list[str]]], skipped: set[str]) -> dict[int, list[list[str]]]:
    return {n: [[a for a in wave if a not in skipped] for wave in waves] for n, waves in steps.items()}


class RunPlanner(BaseAgent):
    manifest = manifest(
        "M01.1",
        "Run Planner",
        "llm",
        "RunState CompanyProfile CompletenessReport StageDecision",
        "JobPlan",
        "qwen",
        token_cap=3000,
        timeout_s=240,
    )
    sub_agents = {
        "Job graph builder": build_graph,
        "Dependency resolver": resolve_waves,
        "Cost estimator": estimate_cost,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        pipeline = ctx.config.load("pipeline")
        stage = ctx.latest(StageDecision)
        complete = ctx.latest(CompletenessReport)
        profile = ctx.latest(CompanyProfile)
        stage_name = stage.stage if stage else (profile.stage if profile else "operating")
        optional: dict[str, dict[str, Any]] = pipeline["optional"]
        defaults = [a for a, o in optional.items() if stage_name in o["default_for"]]
        options: list[dict[str, str | int | float | bool | None]] = [
            {"id": a, "purpose": o["purpose"], "usual_for_stage": a in defaults} for a, o in optional.items()
        ]
        parts: list[Any] = [
            ChoicePart(
                label="company",
                options=[{"stage": stage_name, "field_coverage": complete.score if complete else 0.0}],
            ),
            ChoicePart(label="optional_analyses", options=options),
        ]

        def check(reply: PlanChoice) -> str | None:
            unknown = set(reply.chosen) - set(optional)
            return f"unknown ids {sorted(unknown)}" if unknown else None

        answer = await ctx.qwen.ask(self.manifest, PlanChoice, parts, check, num_predict=500)
        chosen = sorted(set(answer.value.chosen)) if answer.value else defaults
        # Exploratory extras only ever add to what the stage normally gets.
        chosen = sorted({*chosen, *defaults})
        skipped = {a: "not chosen by the run plan" for a in optional if a not in chosen}
        steps = without(full_plan(pipeline), set(skipped))
        plan = JobPlan(
            steps=steps,
            optional=chosen,
            skipped=skipped,
            source="qwen" if answer.value else "default",
            estimated_seconds=estimate_cost(steps, pipeline["seconds"]),
        )
        problems = []
        if answer.value is None:
            problems.append(Problem(code="qwen_fallback", message=f"Default plan used: {answer.outcome}"))
        return Result(status="ok", records=[plan], problems=problems, usage=Usage(**answer.usage.model_dump()))
