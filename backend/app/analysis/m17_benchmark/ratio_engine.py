from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.analysis.panel import PANEL_READS, load_panel
from app.analysis.ratios import Values, history, peer_rows, ratio
from app.contracts import AnalysisResult, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def group_ratios(values: Values, table: Mapping[str, Any], group: str) -> dict[str, float | None]:
    return {k: ratio(values, table["ratios"][k], table["scale"]) for k in table["groups"][group]}


def cost_ratios(values: Values, table: Mapping[str, Any]) -> dict[str, float | None]:
    return group_ratios(values, table, "cost")


def margins(values: Values, table: Mapping[str, Any]) -> dict[str, float | None]:
    return group_ratios(values, table, "returns")


def working_capital(values: Values, table: Mapping[str, Any]) -> dict[str, float | None]:
    return group_ratios(values, table, "working_capital")


def all_ratios(values: Values, table: Mapping[str, Any]) -> dict[str, float | None]:
    return cost_ratios(values, table) | margins(values, table) | working_capital(values, table)


class RatioEngine(BaseAgent):
    manifest = manifest("M17.1", "Ratio Engine", "engine", PANEL_READS, "AnalysisResult")
    sub_agents = {"Cost ratios": cost_ratios, "Margins and returns": margins, "Working-capital days": working_capital}

    async def run(self, task: Task, ctx: Context) -> Result:
        panel = load_panel(ctx)
        if panel is None:
            return Result.missing("panel snapshot")
        table, main = ctx.config.load("ratios"), panel.main()
        company = all_ratios(main[1].values, table) if main else {}
        years = {p: all_ratios(v, table) for p, v in history(ctx.profile(), panel.snapshot.unit).items()}
        values: dict[str, Any] = {
            "company": company,
            "scenario": main[0] if main else None,
            "period": main[1].period if main else None,
            "company_years": years,
            "peers": {n: all_ratios(row, table) for n, row in zip(panel.names, peer_rows(panel), strict=True)},
            "units": {k: v["unit"] for k, v in table["ratios"].items()},
            "labels": {k: v["label"] for k, v in table["ratios"].items()},
            "skipped": sorted(k for k, v in company.items() if v is None),
        }
        return Result.of(
            [
                AnalysisResult(
                    module="M17",
                    agent_id="M17.1",
                    topic="ratios",
                    snapshot_id=panel.snapshot.snapshot_id,
                    seed=ctx.seed,
                    values=values,
                    references=[panel.snapshot.id],
                )
            ]
        )
