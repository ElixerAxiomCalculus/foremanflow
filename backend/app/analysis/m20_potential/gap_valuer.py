from __future__ import annotations

from typing import Any

from app.analysis.panel import load_panel
from app.contracts import AnalysisResult, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def rupee_values(gaps: dict[str, float]) -> dict[str, float]:
    """Equation 11: figure less target."""
    return {k: -v for k, v in gaps.items()}


def corrected_values(raw: dict[str, float], figures: dict[str, float], shift: float) -> dict[str, float]:
    """Raw values moved by the bias of the score; the slack stays."""
    return {k: v + shift * figures[k] for k, v in raw.items()}


def value_interval(figure: float, slack: float, score: tuple[float, float]) -> tuple[float, float]:
    """Carry the interval of the score over to money."""
    return (1 - score[1]) * figure + slack, (1 - score[0]) * figure + slack


def stands_out(raw: float, slack: float, figure: float) -> bool:
    """More than the general reduction, by at least a hundredth of the figure."""
    return raw > 1e-6 and slack > 0.01 * figure


def ranking(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Yearly costs first, then capital; larger values first."""
    ordered = sorted(rows, key=lambda r: (r["kind"] == "capital", -r["value"], r["line"]))
    return [{**r, "rank": i} for i, r in enumerate(ordered, start=1)]


class GapValuer(BaseAgent):
    manifest = manifest(
        "M20.1", "Gap Valuer", "engine", "AnalysisResult CompanyFigures CompanyProfile PanelSnapshot", "AnalysisResult"
    )
    sub_agents = {"Rupee value per gap": rupee_values, "Interval on value": value_interval, "Ranking": ranking}

    async def run(self, task: Task, ctx: Context) -> Result:
        found = {r.topic: r for r in ctx.read(AnalysisResult)}
        envelopment, uncertainty = found.get("envelopment"), found.get("uncertainty")
        main = envelopment.values["main"] if envelopment else None
        row = envelopment.values["company"].get(main) if envelopment and main else None
        if envelopment is None or main is None or row is None or row.get("status") != "optimal":
            return Result.missing("company targets")
        panel = load_panel(ctx)
        point = panel.point(main) if panel else None
        if panel is None or point is None:
            return Result.missing("company figures")
        labels = ctx.config.load("variables")["variables"]
        capital = ctx.config.get("ratios", "capital_lines")
        bounds = uncertainty.intervals.get("company") if uncertainty else None
        figures = dict(zip(panel.inputs, map(float, point[0]), strict=True))
        corrected = uncertainty.values["company"]["corrected"] if uncertainty and bounds else row["theta"]
        raw = rupee_values(row["input_gaps"])
        rows, intervals = [], {}
        for line, value in corrected_values(raw, figures, row["theta"] - corrected).items():
            slack = row["input_slacks"][line]
            limits = value_interval(figures[line], slack, bounds) if bounds else None
            kind = "capital" if line in capital else "cost"
            rows.append(
                {
                    "line": line,
                    "kind": kind,
                    "label": labels[line]["label"].lower(),
                    "name": labels[line]["label"],
                    "figure": figures[line],
                    "value": value,
                    "raw": raw[line],
                    "interval": limits,
                    "slack": slack,
                    "stands_out": stands_out(raw[line], slack, figures[line]),
                    "cut": raw[line] / figures[line] if figures[line] else 0.0,
                }
            )
            if limits:
                intervals[line] = limits
        values = {
            "gaps": ranking(rows),
            "theta": corrected,
            "raw_theta": row["theta"],
            "general_cut": 1 - row["theta"],
            "scenario": main,
            "unit": panel.snapshot.unit,
            "period": row["period"],
            "yearly_total": sum(r["value"] for r in rows if r["kind"] == "cost"),
            "capital_total": sum(r["value"] for r in rows if r["kind"] == "capital"),
        }
        warnings = [] if bounds else ["No interval on the values: the score has none."]
        references = [r.id for r in (envelopment, uncertainty) if r]
        return Result.of(
            [
                AnalysisResult(
                    module="M20",
                    agent_id="M20.1",
                    topic="gap_values",
                    snapshot_id=envelopment.snapshot_id,
                    seed=ctx.seed,
                    values=values,
                    intervals=intervals,
                    warnings=warnings,
                    references=references,
                )
            ]
        )
