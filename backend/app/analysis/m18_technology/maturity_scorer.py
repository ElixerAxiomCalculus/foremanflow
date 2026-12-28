from __future__ import annotations

from collections import defaultdict
from typing import Any

from app.contracts import AnalysisResult, Peer, Result, Task, Taxonomy, TechObservation
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def best_levels(rows: list[TechObservation]) -> dict[str, TechObservation]:
    """Highest quoted level of each capability; official evidence goes first."""
    out: dict[str, TechObservation] = {}
    for o in rows:
        if o.level is None or not o.quote:
            continue
        old = out.get(o.capability)
        rank = (int(o.tier) <= 2, o.level)
        if old is None or rank > (int(old.tier) <= 2, old.level or 0):
            out[o.capability] = o
    return out


def weighted_index(levels: dict[str, int], weights: dict[str, float]) -> float:
    return sum(w * levels[k] / 4 for k, w in weights.items() if k in levels)


def unknown_range(levels: dict[str, int], weights: dict[str, float]) -> dict[str, float]:
    """Equation 9: a capability without evidence widens the range."""
    known = sum(w for k, w in weights.items() if k in levels)
    low = weighted_index(levels, weights)
    return {"low": low, "high": low + sum(w for k, w in weights.items() if k not in levels), "coverage": known}


class MaturityScorer(BaseAgent):
    manifest = manifest("M18.1", "Maturity Scorer", "engine", "TechObservation Taxonomy Peer", "AnalysisResult")
    sub_agents = {
        "Level per capability": best_levels,
        "Weighted index": weighted_index,
        "Unknown-aware range": unknown_range,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        taxonomy = ctx.latest(Taxonomy)
        if taxonomy is None:
            return Result.missing("capability list")
        listed = [c for c in taxonomy.capabilities if not c.get("proposed")]
        weights = {c["id"]: float(c["weight"]) for c in listed}
        chosen = {p.firm_id for p in ctx.read(Peer) if p.decision == "include"}
        rows: dict[str, list[TechObservation]] = defaultdict(list)
        for o in ctx.read(TechObservation):
            if o.capability in weights and (o.firm_id == "company" or not chosen or o.firm_id in chosen):
                rows[o.firm_id].append(o)
        firms: dict[str, Any] = {}
        references = [taxonomy.id]
        for firm in sorted({*rows, *chosen, "company"}):
            best = best_levels(rows.get(firm, []))
            levels = {k: o.level or 0 for k, o in best.items()}
            firms[firm] = unknown_range(levels, weights) | {
                "levels": {k: levels.get(k) for k in weights},
                "evidence": {k: o.id for k, o in best.items()},
            }
            references += [o.id for o in best.values()]
        if not any(f["coverage"] > 0 for f in firms.values()):
            return Result.missing("technology evidence")
        values = {
            "firms": firms,
            "weights": weights,
            "names": {c["id"]: c["name"] for c in listed},
            "approved": taxonomy.approved,
            "label": taxonomy.label,
        }
        warnings = [] if taxonomy.approved else ["The capability list and its weights are not approved yet."]
        return Result.of(
            [
                AnalysisResult(
                    module="M18",
                    agent_id="M18.1",
                    topic="maturity",
                    seed=ctx.seed,
                    values=values,
                    warnings=warnings,
                    intervals={k: (v["low"], v["high"]) for k, v in firms.items()},
                    references=references,
                )
            ]
        )
