from __future__ import annotations

from typing import Any

import numpy as np

from app.analysis.engine import dea_input, range_directional
from app.analysis.engine.fast import scores, theta
from app.analysis.panel import load_panel
from app.contracts import AnalysisResult, Problem, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def dea_score(x: np.ndarray, y: np.ndarray, X: np.ndarray, Y: np.ndarray) -> dict[str, Any]:
    """Radial score under variable and constant returns, with scale efficiency."""
    vrs, crs = theta(x, y, X, Y, "vrs"), theta(x, y, X, Y, "crs")
    finite = np.isfinite(vrs)
    weight = float(dea_input(x, y, X, Y, "crs").lambdas.sum())
    size = "best_size" if abs(weight - 1) < 1e-6 else ("too_small" if weight < 1 else "too_large")
    return {"theta": vrs if finite else None, "theta_crs": crs, "scale": crs / vrs if finite else None, "size": size}


def rdm_score(x: np.ndarray, y: np.ndarray, X: np.ndarray, Y: np.ndarray) -> float | None:
    value = range_directional(x, y, X, Y).efficiency
    return float(value) if np.isfinite(value) else None


def targets(
    x: np.ndarray,
    y: np.ndarray,
    X: np.ndarray,
    Y: np.ndarray,
    names: list[str],
    inputs: list[str],
    outputs: list[str],
) -> dict[str, Any]:
    """Slack-adjusted targets, gaps and peer weights."""
    r = dea_input(x, y, X, Y, "vrs")
    if r.status != "optimal":
        return {"status": r.status}
    return {
        "status": r.status,
        "peers": r.peers(names),
        "input_slacks": dict(zip(inputs, map(float, r.input_slacks), strict=True)),
        "input_targets": dict(zip(inputs, map(float, r.input_targets), strict=True)),
        "output_targets": dict(zip(outputs, map(float, r.output_targets), strict=True)),
        "input_gaps": {n: float(t - v) for n, t, v in zip(inputs, r.input_targets, x, strict=True)},
        "input_gap_pct": {n: float(100 * (t - v) / v) for n, t, v in zip(inputs, r.input_targets, x, strict=True) if v},
    }


def score_panel(X: np.ndarray, Y: np.ndarray, names: list[str], negative: bool) -> dict[str, dict[str, Any]]:
    """Every peer firm-year against the full panel."""
    radial = scores(X, Y) if not negative else np.full(len(X), np.nan)
    return {
        n: {"dea": float(radial[j]) if not negative else None, "rdm": rdm_score(X[j], Y[j], X, Y)}
        for j, n in enumerate(names)
    }


class EnvelopmentEngine(BaseAgent):
    manifest = manifest(
        "M16.2",
        "Envelopment Engine",
        "engine",
        "PanelSnapshot CompanyFigures CompanyProfile AnalysisResult",
        "AnalysisResult",
        timeout_s=600,
    )
    sub_agents = {
        "DEA score": dea_score,
        "Range directional model": rdm_score,
        "Slacks, targets, peers": targets,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        panel = load_panel(ctx)
        if panel is None:
            return Result.missing("panel snapshot")
        X, Y = panel.X, panel.Y
        negative = bool((X < 0).any() or (Y < 0).any())
        peers = await ctx.compute(score_panel, X, Y, panel.names, negative)
        company: dict[str, Any] = {}
        warnings: list[str] = []
        main = panel.main()
        for scenario in panel.company:
            point = panel.point(scenario)
            if point is None:
                continue
            x, y = point
            row: dict[str, Any] = {"rdm": rdm_score(x, y, X, Y), "period": panel.company[scenario].period}
            if not negative and (x >= 0).all() and (y >= 0).all():
                row |= dea_score(x, y, X, Y)
                row |= targets(x, y, X, Y, panel.names, panel.inputs, panel.outputs)
                if row["status"] == "infeasible":
                    warnings.append(f"{scenario}: output lies outside the observed peer range.")
                elif (row["theta"] or 0) > 1 + 1e-9:
                    warnings.append(f"{scenario}: figures are better than any mix of peers achieves.")
            company[scenario] = row
        values = {"company": company, "main": main[0] if main else None, "peers": peers, "negative": negative}
        result = AnalysisResult(
            module="M16",
            agent_id="M16.2",
            topic="envelopment",
            snapshot_id=panel.snapshot.snapshot_id,
            seed=ctx.seed,
            values=values,
            warnings=warnings,
            references=[panel.snapshot.id],
        )
        gap = [] if company else [Problem(code="missing_input", message="Company figures are incomplete")]
        return Result.of([result], gap)
