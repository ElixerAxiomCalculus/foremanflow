from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.optimize import brentq

from app.analysis.engine.fast import phi, theta
from app.analysis.panel import PANEL_READS, load_panel
from app.contracts import AnalysisResult, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def input_score(x: np.ndarray, y: np.ndarray, X: np.ndarray, Y: np.ndarray) -> float | None:
    """Score against peers only; above one means better than any peer mix."""
    value = theta(x, y, X, Y)
    return value if math.isfinite(value) else None


def sales_ceiling(x: np.ndarray, y: np.ndarray, X: np.ndarray, Y: np.ndarray) -> float | None:
    """Equation 3: sales best practice reaches with these inputs."""
    value = phi(x, y, X, Y)
    return value * float(y[0]) if math.isfinite(value) and value > 0 else None


def crossing(x: np.ndarray, X: np.ndarray, Y: np.ndarray) -> float | None:
    """Sales level where the input score reaches one, by root finding."""

    def excess(sales: float) -> float:
        value = theta(x, np.array([sales]), X, Y)
        return value - 1 if math.isfinite(value) else 1.0

    low, high = float(Y[:, 0].min()), float(Y[:, 0].max())
    if excess(low) > 0:
        return None
    if excess(high) <= 0:
        return high
    return float(brentq(excess, low, high, xtol=1e-9 * high, rtol=1e-10))


def plan_ranges(rows: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Spread of scores and ceilings over the scenarios."""
    known = {k: r["theta"] for k, r in rows.items() if r["theta"] is not None}
    tops = {k: r["ceiling"] for k, r in rows.items() if r["ceiling"] is not None}
    return {
        "scenarios": list(rows),
        "theta": [min(known.values()), max(known.values())] if known else None,
        "ceiling": [min(tops.values()), max(tops.values())] if tops else None,
        "above_best_practice": [k for k, r in rows.items() if r["state"] != "within"],
    }


def score_plan(x: np.ndarray, y: np.ndarray, X: np.ndarray, Y: np.ndarray) -> dict[str, Any]:
    value, ceiling, sales = input_score(x, y, X, Y), sales_ceiling(x, y, X, Y), float(y[0])
    state = "outside the peer range" if value is None else ("above best practice" if value > 1 + 1e-9 else "within")
    cross = crossing(x, X, Y) if Y.shape[1] == 1 else None
    top = cross or ceiling or sales
    grid = [float(s) for s in np.linspace(0.6 * top, 1.05 * top, 10)]
    sweep = [[s, input_score(x, np.array([s]), X, Y)] for s in grid] if Y.shape[1] == 1 else []
    return {
        "theta": value,
        "sales": sales,
        "ceiling": ceiling,
        "crossing": cross,
        "state": state,
        "sweep": sweep,
        "room": ceiling - sales if ceiling is not None else None,
    }


SCENARIO = {"actual": "Actual", "low": "Low plan", "expected": "Expected plan", "high": "High plan"}


class ScenarioEngine(BaseAgent):
    manifest = manifest("M16.5", "Scenario Engine", "engine", PANEL_READS, "AnalysisResult", timeout_s=600)
    sub_agents = {"Input-side score": input_score, "Sales ceiling": sales_ceiling, "Plan ranges": plan_ranges}

    async def run(self, task: Task, ctx: Context) -> Result:
        panel = load_panel(ctx)
        if panel is None:
            return Result.missing("panel snapshot")
        points = {s: p for s in panel.company if (p := panel.point(s)) is not None}
        points = {s: p for s, p in points.items() if (p[0] >= 0).all() and (p[1] > 0).all() and (p[0] > 0).any()}
        if not points or (panel.X < 0).any() or (panel.Y < 0).any():
            return Result.missing("positive company and peer figures")
        names = list(points)
        rows = dict(
            zip(names, await ctx.compute_map(score_plan, [(*points[s], panel.X, panel.Y) for s in names]), strict=True)
        )
        warnings = []
        for name, row in rows.items():
            if row["state"] == "above best practice":
                warnings.append(f"{SCENARIO[name]} figures: they claim more than any mix of peers achieves (rule R2).")
            elif row["state"] != "within":
                warnings.append(
                    f"{SCENARIO[name]} figures: sales lie outside the peers' range, so no score is given (rule R2)."
                )
        main = panel.main()
        values = {
            "scenarios": rows,
            "ranges": plan_ranges(rows),
            "main": main[0] if main else None,
            "unit": panel.snapshot.unit,
            "plan": any(s != "actual" for s in rows),
        }
        return Result.of(
            [
                AnalysisResult(
                    module="M16",
                    agent_id="M16.5",
                    topic="scenarios",
                    snapshot_id=panel.snapshot.snapshot_id,
                    seed=ctx.seed,
                    values=values,
                    warnings=warnings,
                    references=[panel.snapshot.id],
                )
            ]
        )
