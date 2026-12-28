from __future__ import annotations

import asyncio
from collections import defaultdict
from itertools import combinations
from typing import Any

import numpy as np
import ot
from sklearn.metrics.pairwise import cosine_similarity

from app.contracts import AnalysisResult, Fact, Peer, Problem, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.errors import Unavailable


def class_cosine(shares: dict[str, dict[str, float]]) -> np.ndarray:
    """Equation 10: cosine of the patent-class shares of every pair."""
    codes = sorted({c for s in shares.values() for c in s})
    return np.asarray(cosine_similarity([[s.get(c, 0.0) for c in codes] for s in shares.values()]))


def text_distance(a: np.ndarray, b: np.ndarray) -> float:
    """Earth mover's distance between two sets of title vectors, on cosine cost."""
    cost = np.clip(1 - cosine_similarity(a, b), 0, 2).astype(float)
    return float(ot.emd2(ot.unif(len(a)), ot.unif(len(b)), cost))


def nearest_rivals(firms: list[str], likeness: np.ndarray, most: int = 3) -> dict[str, list[dict[str, Any]]]:
    out = {}
    for i, firm in enumerate(firms):
        order = sorted((j for j in range(len(firms)) if j != i), key=lambda j: (-likeness[i, j], firms[j]))
        out[firm] = [{"firm": firms[j], "cosine": float(likeness[i, j])} for j in order[:most]]
    return out


class PortfolioProximityEngine(BaseAgent):
    manifest = manifest(
        "M18.3", "Portfolio Proximity Engine", "engine", "Fact Peer", "AnalysisResult", "small", timeout_s=900
    )
    sub_agents = {
        "Patent-class cosine": class_cosine,
        "Text-embedding distance": text_distance,
        "Nearest rivals": nearest_rivals,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        chosen = {p.firm_id for p in ctx.read(Peer) if p.decision == "include"}
        facts = [f for f in ctx.read(Fact) if f.firm_id and (f.firm_id in chosen or f.company_id)]
        profiles = {f.firm_id or "": f for f in facts if f.topic == "patent_profile" and f.values.get("shares")}
        if len(profiles) < 2:
            return Result.missing("patent portfolios of two firms")
        shares = {k: profiles[k].values["shares"] for k in sorted(profiles)}
        firms = list(shares)
        likeness = class_cosine(shares)
        titles: dict[str, list[str]] = defaultdict(list)
        for f in facts:
            if f.topic == "patent" and f.firm_id in shares and f.statement:
                titles[f.firm_id or ""].append(f.statement)
        distance: dict[str, float] = {}
        problems = []
        try:
            vectors = {k: await asyncio.to_thread(ctx.models.embed, sorted(set(v))[:200]) for k, v in titles.items()}
            for a, b in combinations(sorted(vectors), 2):
                distance[f"{a} / {b}"] = text_distance(vectors[a], vectors[b])
        except Unavailable:
            problems.append(Problem(code="no_model", message="Patent titles were not compared"))
        values = {
            "firms": firms,
            "cosine": {
                f"{firms[i]} / {firms[j]}": float(likeness[i, j]) for i, j in combinations(range(len(firms)), 2)
            },
            "text_distance": distance,
            "nearest": nearest_rivals(firms, likeness),
            "families": {k: profiles[k].values["families"] for k in firms},
        }
        small = [k for k in firms if profiles[k].values["families"] < 10]
        warnings = [f"Few patent families for {', '.join(small)}: the comparison is rough."] if small else []
        return Result.of(
            [
                AnalysisResult(
                    module="M18",
                    agent_id="M18.3",
                    topic="portfolio_proximity",
                    seed=ctx.seed,
                    values=values,
                    warnings=warnings,
                    references=[profiles[k].id for k in firms],
                )
            ],
            problems,
        )
