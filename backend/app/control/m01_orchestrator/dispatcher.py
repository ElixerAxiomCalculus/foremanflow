from __future__ import annotations

import asyncio
from typing import Any

from langgraph.types import Send

from app.contracts import ControlNote, JobPlan, Result, Task
from app.control.m01_orchestrator.run_planner import full_plan
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def fan_out(node: str, agents: list[str], shared: dict[str, Any]) -> list[Send]:
    """One parallel branch per agent, in sorted order."""
    return [Send(node, {**shared, "agent": agent}) for agent in sorted(agents)]


def limiter(size: int) -> asyncio.Semaphore:
    return asyncio.Semaphore(max(1, size))


def reduce_results(old: list[dict[str, Any]], new: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge branch results in a fixed order, whatever finished first."""
    merged = {(r["step"], r["loop"], r["agent"]): r for r in [*old, *new]}
    return [merged[key] for key in sorted(merged)]


class Dispatcher(BaseAgent):
    manifest = manifest("M01.3", "Dispatcher", "worker", "JobPlan", "ControlNote")
    sub_agents = {
        "Parallel fan-out": fan_out,
        "Concurrency limiter": limiter,
        "Result reducer": reduce_results,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        plan = ctx.latest(JobPlan)
        steps = plan.steps if plan else full_plan(ctx.config.load("pipeline"))
        widths = {str(n): [len(w) for w in waves] for n, waves in steps.items()}
        limit = ctx.config.get("budgets", "max_concurrency")
        values = {"waves": widths, "limit": limit, "agents": sum(map(sum, widths.values()))}
        return Result.of([ControlNote(agent_id="M01.3", topic="dispatch", values=values)])
