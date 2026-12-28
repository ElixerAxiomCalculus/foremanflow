from __future__ import annotations

from typing import Any

from app.contracts import AnalysisResult, ControlNote, PanelSnapshot, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.delivery.m23_visualisation.chart_data import bridge_rows, heatmap_rows, sweep_rows, value_rows


def question_type(rule: dict[str, Any], found: dict[str, AnalysisResult]) -> bool:
    """The question can be answered only when its result exists."""
    return rule["needs"] in found


def data_shape(rule: dict[str, Any], result: AnalysisResult, snapshot: PanelSnapshot | None) -> int:
    """Rows the chart would show."""
    counts = {"cost_bridge": bridge_rows, "gap_values": value_rows, "plan_sweep": sweep_rows}
    if rule["id"] in counts:
        return len(counts[rule["id"]](result))
    if rule["id"] == "capability_heatmap":
        return len({r["firm"] for r in heatmap_rows(result, {})})
    if rule["id"] == "frontier_plot":
        return len(snapshot.rows) if snapshot else 0
    if rule["id"] == "technology_map":
        return len(result.values["points"])
    return 1


def chart_rule_table(
    rules: list[dict[str, Any]], found: dict[str, AnalysisResult], snapshot: PanelSnapshot | None
) -> list[dict[str, Any]]:
    out = []
    for rule in rules:
        if not question_type(rule, found):
            continue
        rows = data_shape(rule, found[rule["needs"]], snapshot)
        if rows:
            out.append({**rule, "as_table": rule["kind"] == "chart" and rows < rule["least"]})
    return out


class ChartSelector(BaseAgent):
    manifest = manifest("M23.1", "Chart Selector", "worker", "AnalysisResult PanelSnapshot", "ControlNote")
    sub_agents = {"Question type": question_type, "Data shape": data_shape, "Chart rule table": chart_rule_table}

    async def run(self, task: Task, ctx: Context) -> Result:
        found = {r.topic: r for r in ctx.read(AnalysisResult)}
        if not found:
            return Result.missing("analysis results")
        plan = chart_rule_table(ctx.config.load("rules/charts")["charts"], found, ctx.latest(PanelSnapshot))
        return Result.of([ControlNote(agent_id="M23.1", topic="chart_plan", values={"charts": plan})])
