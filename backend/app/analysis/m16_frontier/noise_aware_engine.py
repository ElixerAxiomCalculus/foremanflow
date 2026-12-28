from __future__ import annotations

from typing import Any

import numpy as np

from app.analysis.engine import sfa_halfnormal
from app.analysis.engine import stoned as stoned_fit
from app.analysis.engine.dynamic import dynamic_stoned
from app.analysis.panel import load_panel
from app.contracts import AnalysisResult, Problem, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context

UNSETTLED = (
    "SFA votes on the leading firms although its search did not settle on a best fit, "
    "so its scores and its vote are less certain."
)


def fit_sfa(X: np.ndarray, y: np.ndarray, inputs: list[str]) -> dict[str, Any]:
    r = sfa_halfnormal(X, y, names=inputs)
    ok = bool(np.isfinite(r.efficiency).all())
    return {
        "efficiency": [float(e) for e in r.efficiency],
        "wrong_skew": r.wrong_skew,
        "converged": r.converged,
        "sigma_u": r.sigma_u,
        "sigma_v": r.sigma_v,
        "votes": ok and not r.wrong_skew,
        "coefficients": dict(zip(r.terms, map(float, r.beta), strict=True)),
    }


def sfa_note(fit: dict[str, Any]) -> list[str]:
    """A warning when SFA votes without a settled search."""
    return [UNSETTLED] if fit["votes"] and not fit["converged"] else []


def fit_stoned(X: np.ndarray, y: np.ndarray) -> dict[str, Any]:
    r = stoned_fit(X, y, "multiplicative" if (y > 0).all() else "additive")
    ok = bool(np.isfinite(r.efficiency).all())
    return {
        "efficiency": [float(e) for e in r.efficiency],
        "wrong_skew": r.wrong_skew,
        "solver": r.solver_status,
        "sigma_u": r.sigma_u,
        "sigma_v": r.sigma_v,
        "votes": ok and not r.wrong_skew,
    }


class NoiseAwareEngine(BaseAgent):
    manifest = manifest(
        "M16.3",
        "Noise-aware Engine",
        "engine",
        "PanelSnapshot CompanyFigures CompanyProfile",
        "AnalysisResult",
        timeout_s=900,
    )
    sub_agents = {"SFA": fit_sfa, "StoNED": fit_stoned, "Dynamic StoNED (later)": dynamic_stoned}

    async def run(self, task: Task, ctx: Context) -> Result:
        panel = load_panel(ctx)
        if panel is None:
            return Result.missing("panel snapshot")
        X, y, names = panel.X, panel.Y[:, 0], list(panel.names)
        if len(X) < X.shape[1] + 5:
            return Result.missing("enough firm-years for the noise-aware models")
        point = panel.point("actual")
        # Only actual figures join the fit, so a plan cannot move the line.
        if point is not None and (point[0] > 0).all() and point[1][0] > 0:
            X, y, names = np.vstack([X, point[0]]), np.append(y, point[1][0]), [*names, "company"]
        values: dict[str, Any] = {}
        warnings: list[str] = []
        problems: list[Problem] = []
        jobs: dict[str, tuple[Any, ...]] = {"stoned": (fit_stoned, X, y)}
        if (X > 0).all() and (y > 0).all():
            jobs["sfa"] = (fit_sfa, X, y, panel.inputs)
        for name, job in sorted(jobs.items()):
            try:
                fit = await ctx.compute(*job)
            except (RuntimeError, ValueError, np.linalg.LinAlgError) as error:
                problems.append(Problem(code="solver", message=f"{name}: {error}"[:300]))
                continue
            scores = dict(zip(names, fit.pop("efficiency"), strict=True))
            company = scores.pop("company", None)
            values[name] = {**fit, "peers": scores, "company": company}
            if fit["wrong_skew"]:
                warnings.append(f"{name}: residuals have the wrong skew, so this model does not vote.")
            if name == "sfa":
                warnings += sfa_note(fit)
            if fit.get("solver", "optimal") != "optimal":
                warnings.append(f"{name}: solved only approximately.")
        result = AnalysisResult(
            module="M16",
            agent_id="M16.3",
            topic="noise_aware",
            snapshot_id=panel.snapshot.snapshot_id,
            seed=ctx.seed,
            values=values,
            warnings=warnings,
            references=[panel.snapshot.id],
        )
        return Result.of([result], problems)
