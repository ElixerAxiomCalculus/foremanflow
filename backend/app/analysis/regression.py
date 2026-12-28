"""Paired comparison of a new version against the approved one."""

from __future__ import annotations

from typing import Any

import numpy as np
from scipy.stats import binomtest, wilcoxon

from app.analysis.engine.fast import scores
from app.analysis.rule_test import one_industry
from app.analysis.shapes import shaped_industry


def truth_case(shape: str, seed: int, firms: int, quantile: float, votes: int) -> dict[str, float]:
    """How well the engine finds the known truth of one synthetic industry."""
    X, y, truth = shaped_industry(shape, firms, seed=seed)
    flags = one_industry(shape, seed, quantile, votes, firms)
    return {
        "precision": flags["hits"] / max(1, flags["flagged"]),
        "recall": flags["hits"] / max(1, flags["true"]),
        "error": float(np.mean(np.abs(scores(X, y[:, None]) - truth))),
    }


def paired(new: dict[str, dict[str, float]], old: dict[str, dict[str, float]], rule: dict[str, Any]) -> dict[str, Any]:
    """Signed-rank test per metric over the industries both versions share."""
    out: dict[str, Any] = {}
    shared = sorted(new.keys() & old.keys())
    for metric, better in rule["metrics"].items():
        sign = 1 if better == "higher" else -1
        gain = np.array([sign * (new[k][metric] - old[k][metric]) for k in shared])
        gain[np.abs(gain) < 1e-9] = 0.0
        p = float(wilcoxon(gain, alternative="less").pvalue) if gain.any() else 1.0
        worse = bool(p < rule["alpha"] and gain.mean() < 0)
        out[metric] = {"mean_gain": float(gain.mean()) if len(gain) else 0.0, "p": p, "worse": worse}
    return {"cases": len(shared), "metrics": out}


def paired_cases(new: dict[str, bool], old: dict[str, bool], alpha: float) -> dict[str, Any]:
    """Exact sign test on the cases where two prompt versions disagree."""
    shared = new.keys() & old.keys()
    lost = sum(old[k] and not new[k] for k in shared)
    won = sum(new[k] and not old[k] for k in shared)
    p = float(binomtest(lost, lost + won, 0.5, alternative="greater").pvalue) if lost + won else 1.0
    return {"cases": len(shared), "lost": lost, "won": won, "p": p, "worse": p < alpha}
