from __future__ import annotations

import math
from collections.abc import Mapping
from itertools import combinations
from typing import Any

from scipy.stats import kendalltau

from app.analysis.leading import TIE, Scores, vote
from app.contracts import AnalysisResult, PanelSnapshot, Peer, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context

LABELS = {"dea": "DEA", "rdm": "range directional model", "sfa": "SFA", "stoned": "StoNED"}


def model_scores(
    envelopment: Mapping[str, Any] | None, noise: Mapping[str, Any] | None
) -> tuple[dict[str, Scores], dict[str, str]]:
    """Peer scores of the models that may vote, and why others may not."""
    voters: dict[str, Scores] = {}
    silent: dict[str, str] = {}
    peers = envelopment["peers"] if envelopment else {}
    for name in ("dea", "rdm"):
        scores = {n: r[name] for n, r in peers.items() if r[name] is not None}
        if scores:
            voters[name] = scores
        else:
            silent[name] = "no scores for these figures"
    for name in ("sfa", "stoned"):
        fit = (noise or {}).get(name)
        if fit and fit["votes"]:
            voters[name] = fit["peers"]
        else:
            silent[name] = (
                "residuals have the wrong skew" if fit and fit["wrong_skew"] else "the model has no usable result"
            )
    return voters, silent


def agreement(models: Mapping[str, Scores]) -> dict[str, float]:
    """Kendall rank agreement of each pair of models."""
    out = {}
    for a, b in combinations(sorted(models), 2):
        both = sorted(models[a].keys() & models[b].keys())
        tau = (
            float(kendalltau([models[a][n] for n in both], [models[b][n] for n in both]).statistic)
            if len(both) > 2
            else math.nan
        )
        if math.isfinite(tau):
            out[f"{a}/{b}"] = tau
    return out


def disagreements(votes: Mapping[str, int], voters: int) -> list[str]:
    """Firm-years on which the models split evenly."""
    return [n for n, v in votes.items() if voters >= 2 and 2 * v == voters]


def sample_warning(model: Mapping[str, Any] | None) -> str | None:
    if model is None or model["enough"]:
        return None
    return f"Only {model['firm_years']} firm-years; rule R7 asks for {model['needed']}."


def listed(names: list[str], most: int = 12) -> str:
    """Names in one line; a long list says how many follow."""
    shown = names if len(names) <= most else [*names[:most], f"{len(names) - most} more"]
    return " and ".join([", ".join(shown[:-1]), shown[-1]]) if len(shown) > 1 else "".join(shown)


class Adjudicator(BaseAgent):
    manifest = manifest("M16.6", "Adjudicator", "engine", "AnalysisResult PanelSnapshot Peer", "AnalysisResult")
    sub_agents = {"3-of-4 model vote": vote, "Disagreement flag": disagreements, "Sample-size warning": sample_warning}

    async def run(self, task: Task, ctx: Context) -> Result:
        found = {r.topic: r for r in ctx.read(AnalysisResult)}
        envelopment, noise, model = (found.get(t) for t in ("envelopment", "noise_aware", "model"))
        if envelopment is None:
            return Result.missing("frontier scores")
        voters, silent = model_scores(envelopment.values, noise.values if noise else None)
        if not voters:
            return Result.missing("a model that may vote")
        table = ctx.config.load("analysis")
        ballot = vote(voters, table["leading_quantile"], table["leading_votes"])
        warnings = [f"{LABELS[m]} does not vote: {why}." for m, why in sorted(silent.items())]
        able = len(voters) >= ballot["needed"]
        if not able:
            warnings.append(f"Rule R5 names no leading group: {ballot['needed']} votes are needed.")
        if few := sample_warning(model.values if model else None):
            warnings.append(few)
        inexact = [m for m in ("stoned",) if noise and noise.values.get(m, {}).get("solver", "optimal") != "optimal"]
        if inexact:
            warnings.append("StoNED was solved only approximately (rule R4).")
        main = envelopment.values["main"]
        row = envelopment.values["company"].get(main, {}) if main else {}
        own = {"dea": row.get("theta"), "rdm": row.get("rdm")}
        if main == "actual" and noise:
            own |= {m: noise.values[m]["company"] for m in ("sfa", "stoned") if m in noise.values}
        company = {m: v >= ballot["cuts"][m] - TIE for m in voters if (v := own.get(m)) is not None}
        snapshot = ctx.latest(PanelSnapshot)
        years = (
            {f"{r['firm_id']} {r['fiscal_year']}": (r["firm_id"], r["fiscal_year"]) for r in snapshot.rows}
            if snapshot
            else {}
        )
        last: dict[str, tuple[str, str]] = {}
        for name, (firm, year) in years.items():
            last[firm] = max(last.get(firm, ("", "")), (year, name))
        leading = set(ballot["leading"])
        known = {p.firm_id: p.name for p in ctx.read(Peer)}
        firms = sorted(f for f, (_, n) in last.items() if n in leading)
        values = {
            **ballot,
            "leading_firms": firms,
            "leading_names": listed([known.get(f, f) for f in firms]),
            "voter_count": len(voters),
            "silent": silent,
            "agreement": agreement(voters),
            "split": disagreements(ballot["votes"], len(voters)),
            "company": {
                "scenario": main,
                "scores": own,
                "votes": sum(company.values()),
                "voter_count": len(company),
                "voters": sorted(company),
                "leading": len(company) == len(voters) and sum(company.values()) >= ballot["needed"],
                "split": able and 2 * sum(company.values()) == len(company),
            },
        }
        references = [r.id for r in (envelopment, noise, model) if r]
        return Result.of(
            [
                AnalysisResult(
                    module="M16",
                    agent_id="M16.6",
                    topic="leading_group",
                    snapshot_id=envelopment.snapshot_id,
                    seed=ctx.seed,
                    values=values,
                    warnings=warnings,
                    references=references,
                )
            ]
        )
