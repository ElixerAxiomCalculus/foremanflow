from __future__ import annotations

from typing import Any

import numpy as np

from app.analysis.engine.fast import rts_draws, scores
from app.analysis.panel import Panel, load_panel
from app.contracts import AnalysisResult, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def variable_matrix(panel: Panel) -> dict[str, Any]:
    """Size, rank and sample-size rule R7 of the panel."""
    joined = np.column_stack([panel.X, panel.Y])
    scaled = joined / np.where(joined.std(axis=0) > 0, joined.std(axis=0), 1.0)
    m, s = panel.X.shape[1], panel.Y.shape[1]
    need = max(m * s, 3 * (m + s))
    return {
        "firm_years": len(joined),
        "inputs": m,
        "outputs": s,
        "rank": int(np.linalg.matrix_rank(scaled)),
        "full_rank": bool(np.linalg.matrix_rank(scaled) == m + s),
        "needed": need,
        "enough": len(joined) >= need,
    }


def returns_to_scale(ratio: float, null: np.ndarray, level: float = 0.05) -> dict[str, Any]:
    """Reject constant returns when the observed ratio is unusually low."""
    p = float((1 + (null <= ratio).sum()) / (1 + len(null)))
    return {"ratio": ratio, "p_value": p, "supported": "vrs" if p < level else "crs"}


def has_negative(panel: Panel, point: tuple[np.ndarray, np.ndarray] | None) -> bool:
    """Negative values switch the radial models off."""
    company = bool(point and ((point[0] < 0).any() or (point[1] < 0).any()))
    return bool((panel.X < 0).any() or (panel.Y < 0).any() or company)


class ModelBuilder(BaseAgent):
    manifest = manifest(
        "M16.1",
        "Model Builder",
        "engine",
        "PanelSnapshot CompanyFigures CompanyProfile",
        "AnalysisResult",
        timeout_s=600,
    )
    sub_agents = {
        "Variable matrix": variable_matrix,
        "Returns-to-scale choice": returns_to_scale,
        "Negative-value switch": has_negative,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        panel = load_panel(ctx)
        if panel is None:
            return Result.missing("panel snapshot")
        values = variable_matrix(panel)
        main = panel.main()
        negative = has_negative(panel, panel.point(main[0]) if main else None)
        values |= {"negative": negative, "rts_used": "vrs", "models": ["rdm"] if negative else ["dea", "rdm"]}
        warnings = []
        if not values["enough"]:
            warnings.append(f"Only {values['firm_years']} firm-years; rule R7 asks for {values['needed']}.")
        if not values["full_rank"]:
            warnings.append("Two or more variables carry the same information.")
        if not negative and len(panel.X) >= 5:
            table = ctx.config.load("analysis")
            crs = await ctx.compute(scores, panel.X, panel.Y, "crs")
            vrs = await ctx.compute(scores, panel.X, panel.Y, "vrs")
            chunks = table["chunks"]
            jobs = [(panel.X, panel.Y, crs, table["rts_draws"] // chunks, ctx.seed + 1000 + i) for i in range(chunks)]
            null = np.concatenate(await ctx.compute_map(rts_draws, jobs))
            values["returns_to_scale"] = returns_to_scale(float(crs.sum() / vrs.sum()), null)
        result = AnalysisResult(
            module="M16",
            agent_id="M16.1",
            topic="model",
            snapshot_id=panel.snapshot.snapshot_id,
            seed=ctx.seed,
            values=values,
            warnings=warnings,
            references=[panel.snapshot.id],
        )
        return Result.of([result])
