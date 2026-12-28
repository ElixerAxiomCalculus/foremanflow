from __future__ import annotations

from collections import defaultdict

import numpy as np

from app.analysis.flags import changes
from app.analysis.outliers import frontier_influence, ratio_outliers
from app.contracts import Observation, QualityFlag, Result, Task, VariableSet
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def needs_rereading(rows: list[Observation], ratios: np.ndarray, others: np.ndarray, jump: float) -> bool:
    """A value read from a page whose share also breaks with the firm's other years."""
    from_page = any(o.provenance.method in ("pdf_table", "html_text") for o in rows)
    if not from_page or not len(others):
        return False
    return bool(np.max(np.abs(np.log(ratios / np.median(others, axis=0)))) > np.log(jump))


class OutlierDetector(BaseAgent):
    manifest = manifest(
        "M11.4", "Outlier Detector", "engine", "Observation VariableSet QualityFlag", "QualityFlag", timeout_s=900
    )
    sub_agents = {
        "Ratio outliers": ratio_outliers,
        "Influence on frontier": frontier_influence,
        "Re-extract trigger": needs_rereading,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        chosen = ctx.latest(VariableSet)
        inputs = chosen.inputs if chosen else ctx.config.get("variables", "default_inputs")
        outputs = chosen.outputs if chosen else ctx.config.get("variables", "default_outputs")
        rules = ctx.config.load("analysis")["quality"]
        cells: dict[tuple[str, str], dict[str, Observation]] = defaultdict(dict)
        for o in ctx.read(Observation):
            if o.stage == "resolved" and o.variable in inputs + outputs and o.value > 0:
                cells[(o.firm_id, o.fiscal_year)][o.variable] = o
        full = {k: v for k, v in sorted(cells.items()) if len(v) == len(inputs + outputs)}
        if not full:
            return Result.missing("complete firm-years")
        X = np.array([[float(v[i].value) for i in inputs] for v in full.values()])
        Y = np.array([[float(v[o].value) for o in outputs] for v in full.values()])
        flagged = ratio_outliers(X / Y[:, :1], rules["outlier_z"], rules["forest_min_rows"], ctx.seed)
        influence = await ctx.compute(frontier_influence, X, Y)
        firms = np.array([f for f, _ in full])
        ratios = X / Y[:, :1]
        found: list[QualityFlag] = []
        for i, (firm, year) in enumerate(full):
            if flagged[i]:
                mine = (firms == firm) & (np.arange(len(firms)) != i)
                again = needs_rereading(list(full[(firm, year)].values()), ratios[i], ratios[mine], rules["jump_ratio"])
                found.append(
                    QualityFlag(
                        firm_id=firm,
                        fiscal_year=year,
                        check="ratio",
                        severity="reject" if again else "warn",
                        message="Cost shares are far from those of the other firms",
                    )
                )
            if influence[i] > rules["influence"]:
                found.append(
                    QualityFlag(
                        firm_id=firm,
                        fiscal_year=year,
                        check="influence",
                        severity="warn",
                        statistic=float(influence[i]),
                        message="This firm alone moves the scores of the others",
                    )
                )
        return Result.of(changes(ctx.read(QualityFlag), found, ("ratio", "influence")))
