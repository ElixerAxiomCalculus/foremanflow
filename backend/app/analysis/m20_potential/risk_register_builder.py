from __future__ import annotations

from typing import Any

from app.contracts import AnalysisResult, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def field(values: Any, path: str) -> Any:
    """Value at a path, or None when any part is missing."""
    for part in path.split("/"):
        if not isinstance(values, dict) or part not in values:
            return None
        values = values[part]
    return values


def applies(rule: dict[str, Any], result: AnalysisResult | None) -> bool:
    value = field(result.values, rule["path"]) if result else None
    if rule["test"] == "absent":
        return value is None
    if value is None:
        return False
    return {
        "above": lambda: value > rule["value"],
        "below": lambda: value < rule["value"],
        "is": lambda: value == rule["value"],
        "fewer": lambda: len(value) < rule["value"],
        "filled": lambda: bool(value),
    }[rule["test"]]()


def group_risks(rules: list[dict[str, Any]], found: dict[str, AnalysisResult], group: str) -> list[dict[str, Any]]:
    return [
        {k: r[k] for k in ("id", "group", "text", "likelihood", "impact")}
        | {"score": r["likelihood"] * r["impact"], "topic": r["topic"]}
        for r in rules
        if r["group"] == group and applies(r, found.get(r["topic"]))
    ]


def data_risks(rules: list[dict[str, Any]], found: dict[str, AnalysisResult]) -> list[dict[str, Any]]:
    return group_risks(rules, found, "data")


def market_risks(rules: list[dict[str, Any]], found: dict[str, AnalysisResult]) -> list[dict[str, Any]]:
    return group_risks(rules, found, "market")


def execution_risks(rules: list[dict[str, Any]], found: dict[str, AnalysisResult]) -> list[dict[str, Any]]:
    return group_risks(rules, found, "execution")


class RiskRegisterBuilder(BaseAgent):
    manifest = manifest("M20.4", "Risk Register Builder", "worker", "AnalysisResult", "AnalysisResult")
    sub_agents = {"Data risks": data_risks, "Market risks": market_risks, "Execution risks": execution_risks}

    async def run(self, task: Task, ctx: Context) -> Result:
        found = {r.topic: r for r in ctx.read(AnalysisResult)}
        if not found:
            return Result.missing("analysis results")
        table = ctx.config.load("rules/risks")
        rows = [r for group in (data_risks, market_risks, execution_risks) for r in group(table["rules"], found)]
        rows.sort(key=lambda r: (-r["score"], r["id"]))
        rows = rows[: table["limits"]["most"]]
        return Result.of(
            [
                AnalysisResult(
                    module="M20",
                    agent_id="M20.4",
                    topic="risks",
                    seed=ctx.seed,
                    values={"risks": rows, "tested": len(table["rules"])},
                    references=sorted({found[r["topic"]].id for r in rows if r["topic"] in found}),
                )
            ]
        )
