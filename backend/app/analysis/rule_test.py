"""Precision and recall of rule R5 where true efficiency is known."""

from __future__ import annotations

from typing import Any

import numpy as np

from app.analysis.engine import range_directional, sfa_halfnormal, stoned
from app.analysis.engine.fast import scores
from app.analysis.leading import vote
from app.analysis.shapes import shaped_industry


def named_scores(X: np.ndarray, y: np.ndarray, dea: np.ndarray, sfa: Any, sto: Any) -> dict[str, dict[str, float]]:
    """Scores of the voting models; a model with wrong skew abstains."""
    Y = y[:, None]
    models = {
        "dea": dea,
        "rdm": np.array([range_directional(X[j], Y[j], X, Y).efficiency for j in range(len(X))]),
        "sfa": None if sfa.wrong_skew else sfa.efficiency,
        "stoned": None if sto.wrong_skew else sto.efficiency,
    }
    return {k: {str(i): float(e) for i, e in enumerate(v)} for k, v in models.items() if v is not None}


def models_of(X: np.ndarray, y: np.ndarray) -> dict[str, dict[str, float]]:
    """All four models on one industry."""
    return named_scores(X, y, scores(X, y[:, None]), sfa_halfnormal(X, y), stoned(X, y, "multiplicative"))


def one_industry(
    shape: str, seed: int, quantile: float, wanted: int, firms: int = 40, leading: float = 0.90
) -> dict[str, int]:
    """Counts of true and false flags for the rule and for raw DEA."""
    X, y, truth = shaped_industry(shape, firms, seed=seed)
    dea = scores(X, y[:, None])
    sfa, sto = sfa_halfnormal(X, y), stoned(X, y, "multiplicative")
    named = named_scores(X, y, dea, sfa, sto)
    ballot = vote(named, quantile, wanted)
    flagged = {int(i) for i in ballot["leading"]}
    # The earlier rule fell back to more than half when a model could not vote.
    half = wanted if len(named) >= 4 else len(named) // 2 + 1
    majority = {int(i) for i, n in ballot["votes"].items() if n >= half}
    raw = {int(i) for i in np.flatnonzero(dea >= 1 - 1e-6)}
    true = {int(i) for i in np.flatnonzero(truth >= leading)}
    return {
        "true": len(true),
        "flagged": len(flagged),
        "hits": len(flagged & true),
        "raw": len(raw),
        "raw_hits": len(raw & true),
        "majority": len(majority),
        "majority_hits": len(majority & true),
        "sfa_abstained": int(sfa.wrong_skew),
        "stoned_abstained": int(sto.wrong_skew),
    }


def summary(rows: list[dict[str, int]]) -> dict[str, float]:
    t = {k: sum(r[k] for r in rows) for k in rows[0]}
    return {
        "precision": t["hits"] / max(1, t["flagged"]),
        "recall": t["hits"] / max(1, t["true"]),
        "raw_precision": t["raw_hits"] / max(1, t["raw"]),
        "raw_recall": t["raw_hits"] / max(1, t["true"]),
        "majority_precision": t["majority_hits"] / max(1, t["majority"]),
        "majority_recall": t["majority_hits"] / max(1, t["true"]),
        **t,
    }
