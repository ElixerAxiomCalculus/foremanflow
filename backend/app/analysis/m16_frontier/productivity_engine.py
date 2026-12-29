from __future__ import annotations

import itertools
import math
from typing import Any

import numpy as np

from app.analysis.engine.dynamic import dynamic_stoned, malmquist
from app.analysis.panel import PANEL_READS, Panel, load_panel
from app.analysis.ratios import history
from app.contracts import AnalysisResult, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context

Points = dict[str, tuple[np.ndarray, np.ndarray]]


def pair_change(early: Points, late: Points, own: tuple[Points, Points]) -> dict[str, dict[str, float]]:
    """Malmquist index of every firm seen in both years; the company never sets the frontier."""
    X1, Y1 = (np.array([p[i] for p in early.values()]) for i in (0, 1))
    X2, Y2 = (np.array([p[i] for p in late.values()]) for i in (0, 1))
    out = {}
    for name in [*(early.keys() & late.keys()), *(own[0].keys() & own[1].keys())]:
        a, b = (early | own[0])[name], (late | own[1])[name]
        row = malmquist(*a, X1, Y1, *b, X2, Y2)
        if all(math.isfinite(v) for v in row.values()):
            out[name] = row
    return dict(sorted(out.items()))


def average(rows: dict[str, dict[str, float]], part: str) -> float | None:
    """Geometric mean over the peers."""
    logs = [math.log(r[part]) for name, r in rows.items() if name != "company"]
    return float(math.exp(np.mean(logs))) if logs else None


def frontier_shift(rows: dict[str, dict[str, float]]) -> float | None:
    return average(rows, "frontier_shift")


def catch_up(rows: dict[str, dict[str, float]]) -> float | None:
    return average(rows, "catch_up")


def by_year(panel: Panel) -> dict[str, Points]:
    out: dict[str, Points] = {}
    for i, (firm, year) in enumerate(zip(panel.firms, panel.years, strict=True)):
        if (panel.X[i] > 0).all() and (panel.Y[i] > 0).all():
            out.setdefault(year, {})[firm] = (panel.X[i], panel.Y[i])
    return dict(sorted(out.items()))


class ProductivityEngine(BaseAgent):
    manifest = manifest("M16.7", "Productivity Engine", "engine", PANEL_READS, "AnalysisResult", timeout_s=600)
    sub_agents = {"Malmquist index": pair_change, "Frontier shift": frontier_shift, "Catch-up": catch_up}

    async def run(self, task: Task, ctx: Context) -> Result:
        panel = load_panel(ctx)
        years = by_year(panel) if panel else {}
        if panel is None or len(years) < 2:
            return Result.missing("at least two years of peer figures")
        rule = ctx.config.get("analysis", "productivity")
        names = [*panel.inputs, *panel.outputs]
        # Constant returns make the index free of the price level of each year.
        own: dict[str, Points] = {}
        for period, v in history(ctx.profile(), panel.snapshot.unit).items():
            if all(v.get(n, 0) > 0 for n in names):
                point = (np.array([v[n] for n in panel.inputs]), np.array([v[n] for n in panel.outputs]))
                own[period] = {"company": point}
        labels = list(years)
        jobs = [(years[a], years[b], (own.get(a, {}), own.get(b, {}))) for a, b in itertools.pairwise(labels)]
        found = await ctx.compute_map(pair_change, jobs)
        steps = [
            {
                "from": a,
                "to": b,
                "firms": rows,
                "index": average(rows, "index"),
                "frontier_shift": frontier_shift(rows),
                "catch_up": catch_up(rows),
                "company": rows.get("company"),
            }
            for a, b, rows in zip(labels, labels[1:], found, strict=False)
        ]
        warnings = []
        values: dict[str, Any] = {"steps": steps, "years": labels, "dynamic": None}
        size = len(panel.names)
        if panel.Y.shape[1] == 1 and len(labels) >= rule["min_years"] and size <= rule["max_rows"]:
            years_run = [int(y[-4:]) for y in panel.years]
            values["dynamic"] = await ctx.compute(dynamic_stoned, panel.X, panel.Y[:, 0], panel.firms, years_run)
        else:
            warnings.append(
                "No comparison over time: it needs one output, three years of figures and a group of moderate size."
            )
        if "company" not in {n for s in steps for n in s["firms"]}:
            warnings.append("The company's own change needs its figures for two years.")
        return Result.of(
            [
                AnalysisResult(
                    module="M16",
                    agent_id="M16.7",
                    topic="productivity",
                    snapshot_id=panel.snapshot.snapshot_id,
                    seed=ctx.seed,
                    values=values,
                    warnings=warnings,
                    references=[panel.snapshot.id],
                )
            ]
        )
