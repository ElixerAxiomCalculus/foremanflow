from __future__ import annotations

from typing import Any

import numpy as np
from SALib.analyze import sobol as sobol_analyze
from SALib.sample import sobol as sobol_sample

from app.analysis.own_figures import own_money, own_number
from app.contracts import AnalysisResult, CompanyProfile, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context

NAMES = ("average_price", "variable_cost_per_unit", "units_sold", "fixed_cost")


def contribution(price: float, variable: float) -> dict[str, float]:
    return {"per_unit": price - variable, "share": (price - variable) / price}


def break_even(price: float, variable: float, fixed: float) -> float | None:
    """Units at which contribution covers the fixed cost."""
    return fixed / (price - variable) if price > variable else None


def profit(rows: np.ndarray) -> np.ndarray:
    price, variable, units, fixed = rows.T
    return (price - variable) * units - fixed


def sensitivity(point: list[float], swing: float, samples: int, seed: int) -> dict[str, dict[str, float]]:
    """Sobol shares of the profit's variance, and the profit change for one percent more of each figure."""
    problem = {
        "num_vars": len(point),
        "names": list(NAMES),
        "bounds": [[v * (1 - swing), v * (1 + swing)] for v in point],
    }
    rows = sobol_sample.sample(problem, samples, calc_second_order=False, seed=seed)
    found = sobol_analyze.analyze(problem, profit(rows), calc_second_order=False, seed=seed)
    base = float(profit(np.array([point]))[0])
    out = {}
    for i, name in enumerate(NAMES):
        up = list(point)
        up[i] *= 1.01
        change = float(profit(np.array([up]))[0]) - base
        out[name] = {"share": float(found["ST"][i]), "one_percent": change}
    return out


class UnitEconomicsEngine(BaseAgent):
    manifest = manifest("M17.5", "Unit Economics Engine", "engine", "CompanyProfile", "AnalysisResult")
    sub_agents = {"Contribution margin": contribution, "Break-even volume": break_even, "Sensitivity": sensitivity}

    async def run(self, task: Task, ctx: Context) -> Result:
        profile = ctx.latest(CompanyProfile)
        if profile is None:
            return Result.missing("company profile")
        known: dict[str, float | None] = {n: own_number(profile, n) for n in NAMES[:3]}
        known["fixed_cost"] = own_money(profile, "fixed_cost", "INR")
        gaps = sorted(k for k, v in known.items() if v is None or v <= 0)
        if gaps:
            return Result.missing(", ".join(gaps).replace("_", " "))
        point = [float(known[n] or 0) for n in NAMES]
        price, variable, units, fixed = point
        rule = ctx.config.get("analysis", "unit_economics")
        level = break_even(price, variable, fixed)
        values: dict[str, Any] = {
            "inputs": dict(zip(NAMES, point, strict=True)),
            "contribution": contribution(price, variable),
            "break_even_units": level,
            "safety_margin": 1 - level / units if level is not None else None,
            "profit": float(profit(np.array([point]))[0]),
            "sensitivity": await ctx.compute(sensitivity, point, rule["swing"], rule["samples"], ctx.seed),
            "swing": rule["swing"],
        }
        warnings = [] if level is not None else ["The variable cost is not below the price, so no volume breaks even."]
        return Result.of(
            [
                AnalysisResult(
                    module="M17",
                    agent_id="M17.5",
                    topic="unit_economics",
                    seed=ctx.seed,
                    values=values,
                    warnings=warnings,
                    references=[profile.id],
                )
            ]
        )
