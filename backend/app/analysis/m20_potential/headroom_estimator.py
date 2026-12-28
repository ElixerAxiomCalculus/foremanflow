from __future__ import annotations

from typing import Any

import numpy as np

from app.analysis.own_figures import own_number
from app.contracts import AnalysisResult, CompanyProfile, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context

LABELS = {"practice": "best practice", "capacity": "installed capacity", "market": "the size of the market"}


def sales_ceiling(scenarios: dict[str, Any]) -> float | None:
    """What peers' best practice sells with the same inputs."""
    main = scenarios["main"]
    return scenarios["scenarios"][main]["ceiling"] if main else None


def capacity_limit(sales: float, utilisation: float | None) -> float | None:
    """Sales at full use of today's capacity and today's prices."""
    return sales * 100 / utilisation if utilisation and 0 < utilisation <= 100 else None


def market_limit(share: dict[str, Any] | None) -> float | None:
    """Largest market estimate times the highest share any peer may hold."""
    if share is None or not share["peers"]:
        return None
    return float(share["total"]["high"] * np.max([v[1] for v in share["peers"].values()]))


class HeadroomEstimator(BaseAgent):
    manifest = manifest("M20.3", "Headroom Estimator", "engine", "AnalysisResult CompanyProfile", "AnalysisResult")
    sub_agents = {"Sales ceiling": sales_ceiling, "Capacity limit": capacity_limit, "Market limit": market_limit}

    async def run(self, task: Task, ctx: Context) -> Result:
        found = {r.topic: r for r in ctx.read(AnalysisResult)}
        scenarios, share, profile = found.get("scenarios"), found.get("market_share"), ctx.latest(CompanyProfile)
        main = scenarios.values["main"] if scenarios else None
        if scenarios is None or main is None or profile is None:
            return Result.missing("sales ceiling")
        sales = float(scenarios.values["scenarios"][main]["sales"])
        limits = {
            "practice": sales_ceiling(scenarios.values),
            "capacity": capacity_limit(sales, own_number(profile, "utilisation")) if main == "actual" else None,
            "market": market_limit(share.values) if share else None,
        }
        known = {k: v for k, v in limits.items() if v is not None}
        if not known:
            return Result.missing("limit on sales")
        limit = min(known, key=lambda k: known[k])
        values = {
            "limits": limits,
            "limit": limit,
            "limit_label": LABELS[limit],
            "value": known[limit],
            "sales": sales,
            "room": max(0.0, known[limit] - sales),
            "unit": scenarios.values["unit"],
            "scenario": main,
        }
        warnings = [f"The limit from {LABELS[k]} is unknown." for k, v in limits.items() if v is None]
        return Result.of(
            [
                AnalysisResult(
                    module="M20",
                    agent_id="M20.3",
                    topic="headroom",
                    snapshot_id=scenarios.snapshot_id,
                    seed=ctx.seed,
                    values=values,
                    warnings=warnings,
                    references=[r.id for r in (scenarios, share) if r],
                )
            ]
        )
