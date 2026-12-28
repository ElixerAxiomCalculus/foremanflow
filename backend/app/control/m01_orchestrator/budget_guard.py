from __future__ import annotations

from typing import Any

from app.contracts import ControlNote, Result, Task, Usage
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def token_cap(usage: Usage, limits: dict[str, Any]) -> str | None:
    total = usage.tokens_in + usage.tokens_out
    if total >= limits["tokens"] or usage.calls >= limits["calls"]:
        return "model budget used up"
    return None


def time_cap(usage: Usage, limits: dict[str, Any]) -> str | None:
    return "time budget used up" if usage.seconds >= limits["seconds"] else None


def retry_cap(usage: Usage, limits: dict[str, Any]) -> str | None:
    return "retry budget used up" if usage.retries >= limits["retries"] else None


def over_budget(usage: Usage, limits: dict[str, Any], uses_model: bool) -> str | None:
    """Reason to stop before a node, or None."""
    checks = [time_cap(usage, limits), retry_cap(usage, limits)]
    if uses_model:
        checks.append(token_cap(usage, limits))
    return next((c for c in checks if c), None)


class BudgetGuard(BaseAgent):
    manifest = manifest("M01.5", "Budget Guard", "worker", "RunState", "ControlNote")
    sub_agents = {"Token cap": token_cap, "Time cap": time_cap, "Retry cap": retry_cap}

    async def run(self, task: Task, ctx: Context) -> Result:
        state = ctx.run_state()
        limits = ctx.config.load("budgets")["run"]
        usage = state.usage if state else Usage()
        values = {"limits": limits, "used": usage.model_dump(), "stop": over_budget(usage, limits, True)}
        return Result.of([ControlNote(agent_id="M01.5", topic="budget", values=values)])
