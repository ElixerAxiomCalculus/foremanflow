from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np

from app.analysis.engine import dea_input
from app.analysis.panel import PANEL_READS, load_panel
from app.contracts import AnalysisResult, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def composite(lambdas: np.ndarray, X: np.ndarray, Y: np.ndarray) -> tuple[np.ndarray, float]:
    """Inputs and sales of the weighted peer mix."""
    return lambdas @ X, float(lambdas @ Y[:, 0])


def company_to_peer_gap(x: np.ndarray, y: float, mix: tuple[np.ndarray, float]) -> float:
    """Cost for one rupee of sales, company less composite peer (equation 11)."""
    return float(x.sum() / y - mix[0].sum() / mix[1])


def line_by_line(x: np.ndarray, y: float, mix: tuple[np.ndarray, float], names: list[str]) -> list[dict[str, Any]]:
    """Each line's gap; a Shapley split separates input use from output."""
    rows = []
    for i, name in enumerate(names):
        a, b, peer_y = float(x[i]), float(mix[0][i]), mix[1]
        use = 0.5 * (a - b) * (1 / y + 1 / peer_y)
        output = 0.5 * (a + b) * (1 / y - 1 / peer_y)
        rows.append(
            {
                "line": name,
                "company": a / y,
                "peer": b / peer_y,
                "gap": a / y - b / peer_y,
                "from_use": use,
                "from_output": output,
            }
        )
    return rows


def scale_effect(vrs: tuple[np.ndarray, float], crs: tuple[np.ndarray, float]) -> float:
    """Cost per rupee that comes from size: same-size peers less best-size peers."""
    return float(vrs[0].sum() / vrs[1] - crs[0].sum() / crs[1])


def bridge(
    x: np.ndarray, y0: np.ndarray, X: np.ndarray, Y: np.ndarray, names: list[str], capital: list[str]
) -> dict[str, Any] | None:
    vrs = dea_input(x, y0, X, Y, "vrs")
    if vrs.status != "optimal" or y0[0] <= 0:
        return None
    mix, y = composite(vrs.lambdas, X, Y), float(y0[0])
    lines = line_by_line(x, y, mix, names)
    for row in lines:
        row["kind"] = "capital" if row["line"] in capital else "cost"
    crs = dea_input(x, y0, X, Y, "crs")
    size = (
        scale_effect(mix, composite(crs.lambdas, X, Y)) if crs.status == "optimal" and crs.lambdas.sum() > 0 else None
    )
    return {
        "lines": lines,
        "total": company_to_peer_gap(x, y, mix),
        "company_total": float(x.sum() / y),
        "peer_total": float(mix[0].sum() / mix[1]),
        "running_cost_gap": float(sum(r["gap"] for r in lines if r["kind"] == "cost")),
        "capital_gap": float(sum(r["gap"] for r in lines if r["kind"] == "capital")),
        "scale_effect": size,
        "composite_sales": mix[1],
        "peers": vrs.peers(None),
    }


class CostBridgeBuilder(BaseAgent):
    manifest = manifest("M17.3", "Cost Bridge Builder", "engine", PANEL_READS, "AnalysisResult")
    sub_agents = {
        "Company-to-peer gap": company_to_peer_gap,
        "Line-by-line bridge": line_by_line,
        "Scale effect": scale_effect,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        panel = load_panel(ctx)
        if panel is None:
            return Result.missing("panel snapshot")
        main = panel.main()
        point = panel.point(main[0]) if main else None
        if main is None or point is None:
            return Result.missing("company figures")
        if (panel.X < 0).any() or (panel.Y < 0).any() or (point[0] < 0).any() or point[1][0] <= 0:
            return Result.missing("positive figures for the cost bridge")
        capital = ctx.config.get("ratios", "capital_lines")
        values = await ctx.compute(bridge, *point, panel.X, panel.Y, panel.inputs, capital)
        if values is None:
            return Result.missing("a composite peer at this sales level")
        by_index: Mapping[Any, float] = values.pop("peers")
        values["composite"] = {panel.names[int(k)]: v for k, v in by_index.items()}
        labels = ctx.config.load("variables")["variables"]
        for row in values["lines"]:
            row["label"] = labels[row["line"]]["label"].lower()
        values |= {"scenario": main[0], "period": main[1].period, "unit": "per rupee of sales"}
        return Result.of(
            [
                AnalysisResult(
                    module="M17",
                    agent_id="M17.3",
                    topic="cost_bridge",
                    snapshot_id=panel.snapshot.snapshot_id,
                    seed=ctx.seed,
                    values=values,
                    references=[panel.snapshot.id],
                )
            ]
        )
