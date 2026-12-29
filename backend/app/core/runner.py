from __future__ import annotations

import asyncio
import random
from dataclasses import dataclass
from typing import Any

from app.contracts import Problem, Result, RunState, Task, Usage
from app.core.context import Context, Services
from app.core.errors import AppError, BudgetExceeded
from app.core.hashing import stable_hash
from app.core.logging import get_logger

log = get_logger("runner")
TRANSIENT = {"timeout", "rate_limited", "dependency_down"}


@dataclass
class Job:
    agent_key: str
    step: int = 0
    wave: int = 0
    loop: int = 0
    params: dict[str, Any] | None = None

    @property
    def agent_id(self) -> str:
        return self.agent_key.split("#")[0]


def classify(error: BaseException) -> str:
    if isinstance(error, TimeoutError):
        return "timeout"
    return error.error_class if isinstance(error, AppError) else "bug"


class Runner:
    """Runs one agent with limits, retries, tracing and exactly-once saving."""

    def __init__(self, services: Services) -> None:
        self.services = services

    def context(self, agent_id: str, state: RunState) -> Context:
        return Context(
            services=self.services,
            manifest=self.services.registry.get(agent_id).manifest,
            company_id=state.company_id,
            run_id=state.run_id,
            synthetic=state.synthetic,
            offline=state.offline,
            seed=state.seed,
            group_id=state.group_id,
        )

    async def execute(self, job: Job, state: RunState) -> dict[str, Any]:
        store, run_id = self.services.store, state.run_id or "adhoc"
        key = f"{run_id}:{job.step}:{job.loop}:{job.agent_key}"
        if (finished := store.done(key)) is not None:
            return finished
        manifest = self.services.registry.get(job.agent_id).manifest
        params = job.params or {}
        started = self.services.clock.ticks()
        ctx = self.context(job.agent_id, state)
        result, tries = await self._attempts(job, params, ctx, manifest.max_tries, manifest.timeout_s)
        self._explain(result)
        seconds = self.services.clock.ticks() - started
        await asyncio.to_thread(self.services.models.trim)
        records = []
        if result.status != "failed":
            try:
                records = [ctx.adopt(r) for r in result.records]
            except AppError as error:
                result = failure(error)
        usage = result.usage.plus(Usage(seconds=seconds, retries=tries - 1))
        summary: dict[str, Any] = {
            "agent": job.agent_key,
            "step": job.step,
            "loop": job.loop,
            "status": result.status,
            "problems": [p.model_dump() for p in result.problems],
            "records": [[r.record_type, r.id] for r in records][:50],
            "count": len(records),
            "usage": usage.model_dump(),
        }
        if result.status == "failed":
            store.trace(**self._row(job, run_id, summary, usage, params))
            return summary
        store.finish_task(key, run_id, records, summary)
        store.trace(**self._row(job, run_id, summary, usage, params))
        return summary

    def _explain(self, result: Result) -> None:
        """Every part that ran without a model carries the reason."""
        for problem in result.problems:
            if problem.code == "no_model":
                problem.details["reason"] = self.services.models.reason
            elif problem.code == "qwen_fallback":
                problem.details["reason"] = self.services.qwen.reason(problem.message)

    def _row(
        self, job: Job, run_id: str, summary: dict[str, Any], usage: Usage, params: dict[str, Any]
    ) -> dict[str, Any]:
        return {
            "run_id": run_id,
            "kind": "agent",
            "step": job.step,
            "agent_id": job.agent_id,
            "status": summary["status"],
            "seconds": usage.seconds,
            "tokens": usage.tokens_in + usage.tokens_out,
            "input_hash": stable_hash([job.agent_key, job.step, job.loop, params]),
            "payload": summary,
        }

    async def _attempts(
        self, job: Job, params: dict[str, Any], ctx: Context, max_tries: int, timeout: int
    ) -> tuple[Result, int]:
        agent = self.services.registry.get(job.agent_id)
        task = Task(run_id=ctx.run_id, step=job.step, wave=job.wave, loop=job.loop, params=params)
        for attempt in range(1, max_tries + 1):
            try:
                async with asyncio.timeout(timeout):
                    return await agent.run(task, ctx), attempt
            except Exception as error:
                kind = classify(error)
                log.warning("agent_error", agent=job.agent_id, error_class=kind, error=str(error)[:300])
                if kind not in TRANSIENT or attempt == max_tries:
                    if kind == "bug":
                        log.exception("agent_bug", agent=job.agent_id)
                    return failure(error), attempt
                await asyncio.sleep(min(8.0, 0.5 * 2**attempt) * random.uniform(0.5, 1.0))
        raise BudgetExceeded("no attempts were allowed")


def failure(error: BaseException) -> Result:
    kind = classify(error)
    message = error.message if isinstance(error, AppError) else f"{type(error).__name__}: {error}"
    return Result(status="failed", problems=[Problem(code=kind, message=message[:500])])
