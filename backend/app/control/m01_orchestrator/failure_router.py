from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from app.contracts import ControlNote, QualityFlag, Record, Result, ReviewItem, Task, Usage
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.prompting import ChoicePart


class ActionChoice(BaseModel):
    action: str


def allowed_actions(table: dict[str, Any], error_class: str, tries_left: int) -> list[str]:
    """Actions permitted for this error, safest first."""
    actions = list(table["classes"].get(error_class, table["classes"]["default"]))
    if tries_left <= 0:
        actions = [a for a in actions if a not in table["retrying"]]
    return actions or ["human_queue"]


def pick_fallback(actions: list[str]) -> str:
    return actions[0]


def to_human(agent: str, error_class: str, message: str) -> ReviewItem:
    return ReviewItem(
        kind="failure",
        subject=agent,
        question=f"{agent} could not finish ({error_class}). How should the run treat this gap?",
        payload={"message": message},
        raised_by="M01.6",
    )


class FailureRouter(BaseAgent):
    manifest = manifest(
        "M01.6",
        "Failure Router",
        "llm",
        "QualityFlag",
        "ControlNote ReviewItem",
        "qwen",
        token_cap=1600,
        timeout_s=240,
    )
    sub_agents = {"Retry policy": allowed_actions, "Fallback picker": pick_fallback, "Human queue": to_human}

    async def run(self, task: Task, ctx: Context) -> Result:
        table = ctx.config.load("recovery")
        failures = task.params.get("failures")
        if failures is None:
            return self._loop_a(task, ctx, table)
        usage = Usage()
        out: list[Record] = []
        for item in failures:
            action, used = await self._choose(ctx, table, item)
            usage = usage.plus(used)
            values = {"agent": item["agent"], "error_class": item["error_class"], "action": action}
            out.append(ControlNote(agent_id="M01.6", topic="recovery", values=values))
            if action == "human_queue":
                out.append(to_human(item["agent"], item["error_class"], item["message"]))
        return Result(status="ok", records=out, usage=usage)

    async def _choose(self, ctx: Context, table: dict[str, Any], item: dict[str, Any]) -> tuple[str, Usage]:
        actions = allowed_actions(table, item["error_class"], item["tries_left"])
        if len(actions) == 1:
            return actions[0], Usage()
        parts: list[Any] = [
            ChoicePart(
                label="failure",
                options=[{"error_class": item["error_class"], "tries_left": item["tries_left"]}],
            ),
            ChoicePart(label="actions", options=[{"id": a, "meaning": table["actions"][a]} for a in actions]),
        ]
        reply = await ctx.qwen.ask(
            self.manifest,
            ActionChoice,
            parts,
            lambda r: None if r.action in actions else "action not listed",
            60,
        )
        return (reply.value.action if reply.value else pick_fallback(actions)), reply.usage

    def _loop_a(self, task: Task, ctx: Context, table: dict[str, Any]) -> Result:
        """Send rejected values back for re-extraction, at most twice."""
        rejected = [f for f in ctx.read(QualityFlag) if f.severity == "reject"]
        limit = table["limits"]["re_extractions"]
        again = bool(rejected) and task.loop < limit
        values = {"again": again, "loop": task.loop, "rejected": len(rejected)}
        out: list[Record] = [ControlNote(agent_id="M01.6", topic="loop_a", values=values)]
        if rejected and not again:
            for flag in rejected:
                out.append(
                    ReviewItem(
                        kind="quality",
                        subject=f"{flag.firm_id} {flag.fiscal_year or ''} {flag.variable or ''}".strip(),
                        question=f"{flag.message}. Is the stored value right?",
                        payload={"observation_id": flag.observation_id, "check": flag.check},
                        raised_by="M01.6",
                    )
                )
        return Result.of(out)
