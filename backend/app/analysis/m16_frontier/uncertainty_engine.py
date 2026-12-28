from __future__ import annotations

from typing import Any

import numpy as np

from app.analysis.engine.dynamic import order_m
from app.analysis.engine.fast import draws, error_draws, interval, scores, theta
from app.analysis.panel import Panel, load_panel
from app.contracts import AnalysisResult, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


async def bootstrap(ctx: Context, panel: Panel, base: np.ndarray, targets: list[Any], count: int) -> np.ndarray:
    """Simar-Wilson draws split over worker processes with fixed seeds."""
    chunks = ctx.config.get("analysis", "chunks")
    jobs = [(panel.X, panel.Y, base, count // chunks, ctx.seed + i, targets) for i in range(chunks)]
    return np.vstack(await ctx.compute_map(draws, jobs))


def leave_one_out(x: np.ndarray, y: np.ndarray, X: np.ndarray, Y: np.ndarray, firms: list[str]) -> dict[str, float]:
    """Company score when each peer firm is taken away."""
    out = {}
    for firm in sorted(set(firms)):
        keep = np.array([f != firm for f in firms])
        if keep.sum() > X.shape[1]:
            out[firm] = theta(x, y, X[keep], Y[keep])
    return out


class UncertaintyEngine(BaseAgent):
    manifest = manifest(
        "M16.4",
        "Uncertainty Engine",
        "engine",
        "PanelSnapshot CompanyFigures CompanyProfile RunState",
        "AnalysisResult",
        timeout_s=1800,
    )
    sub_agents = {
        "Bootstrap intervals": bootstrap,
        "Leave-one-out": leave_one_out,
        "Order-m (later)": order_m,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        panel = load_panel(ctx)
        if panel is None:
            return Result.missing("panel snapshot")
        if (panel.X < 0).any() or (panel.Y < 0).any():
            return Result.missing("non-negative data for the bootstrap")
        table, state, main = ctx.config.load("analysis"), ctx.run_state(), panel.main()
        full = state is not None and state.depth == "full"
        count = table["report_bootstrap_draws" if full else "bootstrap_draws"]
        base = await ctx.compute(scores, panel.X, panel.Y)
        point = panel.point(main[0]) if main else None
        rows = [(panel.X[j], panel.Y[j]) for j in range(len(panel.X))]
        # Peers need fewer draws than the company's own interval.
        peer_draws = await bootstrap(ctx, panel, base, rows, table["bootstrap_draws"] // 5)
        peers = {n: interval(peer_draws[:, j], base[j]) for j, n in enumerate(panel.names)}
        values: dict[str, Any] = {
            "draws": count,
            "peers": {n: {"theta": float(base[j]), "corrected": peers[n][0]} for j, n in enumerate(panel.names)},
        }
        intervals = {n: (p[1], p[2]) for n, p in peers.items() if np.isfinite(p[1])}
        warnings: list[str] = []
        if point is not None:
            x, y = point
            score = theta(x, y, panel.X, panel.Y)
            values["company"] = {"theta": score if np.isfinite(score) else None}
            if np.isfinite(score):
                draw = await bootstrap(ctx, panel, base, [(x, y)], count)
                corrected, low, high = interval(draw[:, 0], score)
                if np.isfinite(corrected):
                    intervals["company"] = (low, high)
                    values["company"]["corrected"] = corrected
                else:
                    warnings.append("No interval: too few usable bootstrap draws.")
                noise = await ctx.compute(
                    error_draws,
                    panel.X,
                    panel.Y,
                    x,
                    y,
                    table["measurement_error"],
                    table["error_draws"],
                    ctx.seed,
                )
                noise = noise[np.isfinite(noise)]
                values["company"] |= {
                    "without_each_firm": leave_one_out(x, y, panel.X, panel.Y, panel.firms),
                    "measurement_error_sd": float(noise.std()) if len(noise) else None,
                    "order_m": order_m(x, y, panel.X, panel.Y, min(20, len(panel.X)), 200, ctx.seed),
                }
                moved = {k: v for k, v in values["company"]["without_each_firm"].items() if np.isfinite(v)}
                worst = max(moved, key=lambda k: abs(moved[k] - score), default=None)
                values["company"]["most_influential"] = worst
                if worst and abs(moved[worst] - score) > 0.05:
                    warnings.append(f"The score moves by {abs(moved[worst] - score):.2f} without {worst}.")
            else:
                warnings.append("No interval: the company lies outside the observed peer range.")
        result = AnalysisResult(
            module="M16",
            agent_id="M16.4",
            topic="uncertainty",
            snapshot_id=panel.snapshot.snapshot_id,
            seed=ctx.seed,
            values=values,
            intervals=intervals,
            warnings=warnings,
            references=[panel.snapshot.id],
        )
        return Result.of([result])
