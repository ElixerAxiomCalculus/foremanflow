from __future__ import annotations

import io
from typing import Any

import cvxpy as cp
import numpy as np
import pandas as pd
from sklearn.covariance import LedoitWolf

from app.contracts import AnalysisResult, Problem, RawDocument, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.repository.vault import read_raw

COLUMNS = ["product", "fiscal_year", "sales", "contribution"]


def product_returns(data: bytes) -> tuple[pd.DataFrame, pd.Series, pd.Series]:
    """Contribution per rupee of sales by year, the current mix and the largest feasible share."""
    frame = pd.read_csv(io.BytesIO(data))
    if missing := [c for c in COLUMNS if c not in frame]:
        raise ValueError(f"missing columns {missing}")
    frame["sales"], frame["contribution"] = frame["sales"].astype(float), frame["contribution"].astype(float)
    if (frame["sales"] <= 0).any() or frame.duplicated(["product", "fiscal_year"]).any():
        raise ValueError("sales must be positive and each product and year must appear once")
    frame["rate"] = frame["contribution"] / frame["sales"]
    table = frame.pivot(index="fiscal_year", columns="product", values="rate").dropna().sort_index()
    if table.empty:
        raise ValueError("no year holds every product")
    now = frame[frame["fiscal_year"] == table.index.max()].set_index("product")
    mix = now["sales"] / now["sales"].sum()
    caps = now["max_share"].astype(float) / 100 if "max_share" in now else pd.Series(1.0, index=now.index)
    return table, mix.reindex(table.columns), caps.reindex(table.columns).fillna(1.0)


def solve(problem: cp.Problem, w: cp.Variable) -> list[float] | None:
    problem.solve(solver=cp.CLARABEL)
    if problem.status not in ("optimal", "optimal_inaccurate") or w.value is None:
        return None
    found = np.clip(np.asarray(w.value), 0, None)
    return [float(v) for v in found / found.sum()]


def mean_variance(mean: np.ndarray, spread: np.ndarray, caps: np.ndarray, points: int) -> list[dict[str, Any]]:
    """Equation 14 as a set of mixes with the least variance at each level of return."""
    w = cp.Variable(len(mean))
    limits = [cp.sum(w) == 1, w >= 0, w <= caps]
    risk = cp.quad_form(w, cp.psd_wrap(spread))
    least = solve(cp.Problem(cp.Minimize(risk), limits), w)
    most = solve(cp.Problem(cp.Maximize(mean @ w), limits), w)
    if least is None or most is None:
        return []
    out = []
    for target in np.linspace(float(mean @ least), float(mean @ most), points):
        if (mix := solve(cp.Problem(cp.Minimize(risk), [*limits, mean @ w >= target - 1e-9]), w)) is not None:
            v = np.array(mix)
            out.append({"mix": mix, "return": float(mean @ v), "risk": float(np.sqrt(v @ spread @ v))})
    return out


def cvar_mix(rates: np.ndarray, caps: np.ndarray, floor: float, tail: float) -> dict[str, Any] | None:
    """Least average loss in the worst years, at no less return than today's mix."""
    years, products = rates.shape
    w, level, over = cp.Variable(products), cp.Variable(), cp.Variable(years)
    limits = [cp.sum(w) == 1, w >= 0, w <= caps, over >= 0, over >= -rates @ w - level]
    limits.append(rates.mean(axis=0) @ w >= floor - 1e-9)
    goal = level + cp.sum(over) / ((1 - tail) * years)
    mix = solve(cp.Problem(cp.Minimize(goal), limits), w)
    if mix is None:
        return None
    return {"mix": mix, "return": float(rates.mean(axis=0) @ mix), "cvar": float(goal.value)}


def optimise(rates: np.ndarray, mix: np.ndarray, caps: np.ndarray, points: int, tail: float) -> dict[str, Any]:
    mean, spread = rates.mean(axis=0), LedoitWolf().fit(rates).covariance_
    return {
        "mean": mean.tolist(),
        "current": {"return": float(mean @ mix), "risk": float(np.sqrt(mix @ spread @ mix))},
        "frontier": mean_variance(mean, spread, caps, points),
        "cvar": cvar_mix(rates, caps, float(mean @ mix), tail),
    }


class ProductMixOptimiser(BaseAgent):
    manifest = manifest("M20.5", "Product-mix Optimiser", "engine", "RawDocument", "AnalysisResult", timeout_s=300)
    sub_agents = {"Product returns": product_returns, "Mean-variance": mean_variance, "CVaR": cvar_mix}

    async def run(self, task: Task, ctx: Context) -> Result:
        files = [f for f in ctx.read(RawDocument) if f.doc_type == "product_lines" and f.company_id]
        if not files:
            return Result.missing("yearly sales and contribution by product")
        rule = ctx.config.get("analysis", "product_mix")
        try:
            table, mix, caps = product_returns(read_raw(ctx.settings, files[-1].sha256))
        except ValueError as error:
            problem = Problem(code="unreadable", message=f"The product file is not valid: {str(error)[:200]}")
            return Result.of([], [problem])
        if len(table.columns) < rule["min_products"] or len(table) < rule["min_years"]:
            return Result.missing(f"{rule['min_products']} products over {rule['min_years']} years")
        if mix.isna().any() or caps.sum() < 1:
            return Result.missing("product limits that allow a full mix")
        found = await ctx.compute(
            optimise, table.to_numpy(float), mix.to_numpy(float), caps.to_numpy(float), rule["points"], rule["tail"]
        )
        values = {
            "products": [str(c) for c in table.columns],
            "years": [str(y) for y in table.index],
            "current_mix": mix.tolist(),
            "max_share": caps.tolist(),
            "tail": rule["tail"],
            **found,
        }
        warnings = [f"Only {len(table)} years of data: treat the mixes as directions, not as targets."]
        return Result.of(
            [
                AnalysisResult(
                    module="M20",
                    agent_id="M20.5",
                    topic="product_mix",
                    seed=ctx.seed,
                    values=values,
                    warnings=warnings,
                    references=[files[-1].id],
                )
            ]
        )
