from __future__ import annotations

from typing import Any

import numpy as np
from scipy.stats import permutation_test, spearmanr

from app.contracts import AnalysisResult, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context

CAVEAT = "The map shows association only. It does not show that technology is the reason for a cost gap."


def two_axis_map(envelopment: dict[str, Any], maturity: dict[str, Any]) -> list[dict[str, Any]]:
    """Latest cost score of each firm beside its possible range of maturity."""
    latest: dict[str, tuple[str, float]] = {}
    for key, row in envelopment["peers"].items():
        firm, year = key.rsplit(" ", 1)
        score = row["dea"]
        if score is not None and (firm not in latest or year > latest[firm][0]):
            latest[firm] = (year, float(score))
    main = envelopment["main"]
    own = envelopment["company"].get(main, {}).get("theta") if main else None
    points = {firm: score for firm, (_, score) in latest.items()} | ({"company": float(own)} if own else {})
    return [
        {
            "firm": firm,
            "score": score,
            **{k: maturity["firms"][firm][k] for k in ("low", "high", "coverage")},
        }
        for firm, score in sorted(points.items())
        if firm in maturity["firms"] and maturity["firms"][firm]["coverage"] > 0
    ]


def rank_correlation(points: list[dict[str, Any]], rule: dict[str, Any], seed: int) -> dict[str, Any] | None:
    """Spearman correlation over documented peers, tested by reshuffling."""
    used = [p for p in points if p["firm"] != "company" and p["coverage"] >= rule["least_coverage"]]
    scores = np.array([p["score"] for p in used])
    middle = np.array([(p["low"] + p["high"]) / 2 for p in used])
    if len(used) < rule["least_firms"] or not scores.std() or not middle.std():
        return None

    def statistic(x: np.ndarray) -> float:
        return float(spearmanr(x, middle).statistic)

    test = permutation_test(
        (scores,), statistic, permutation_type="pairings", n_resamples=rule["permutations"], rng=seed
    )
    return {"rho": float(test.statistic), "p_value": float(test.pvalue), "firms": len(used)}


def caveat() -> str:
    return CAVEAT


class TechnologyEfficiencyLinker(BaseAgent):
    manifest = manifest("M18.5", "Technology-Efficiency Linker", "engine", "AnalysisResult", "AnalysisResult")
    sub_agents = {"Two-axis map": two_axis_map, "Rank correlation": rank_correlation, "Not-causal caveat": caveat}

    async def run(self, task: Task, ctx: Context) -> Result:
        found = {r.topic: r for r in ctx.read(AnalysisResult)}
        envelopment, maturity = found.get("envelopment"), found.get("maturity")
        if envelopment is None or maturity is None:
            return Result.missing("cost scores and maturity ranges")
        points = two_axis_map(envelopment.values, maturity.values)
        if not points:
            return Result.missing("firms with both a cost score and technology evidence")
        link = rank_correlation(points, ctx.config.get("analysis", "technology_link"), ctx.seed)
        warnings = [caveat()]
        if link is None:
            warnings.append("Too few firms with technology evidence for a correlation.")
        return Result.of(
            [
                AnalysisResult(
                    module="M18",
                    agent_id="M18.5",
                    topic="technology_efficiency",
                    snapshot_id=envelopment.snapshot_id,
                    seed=ctx.seed,
                    values={"points": points, "correlation": link, "caveat": caveat()},
                    warnings=warnings,
                    references=[envelopment.id, maturity.id],
                )
            ]
        )
