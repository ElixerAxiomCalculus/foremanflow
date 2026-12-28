from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

import numpy as np

Scores = Mapping[str, float | None]


# Solver rounding must not split firms that tie at a score of one.
TIE = 1e-6


def top_group(scores: Scores, quantile: float) -> tuple[set[str], float]:
    """Names at or above the quantile of one model, and that cut."""
    known = {n: v for n, v in scores.items() if v is not None and math.isfinite(v)}
    if not known:
        return set(), float("nan")
    cut = float(np.quantile(list(known.values()), quantile))
    return {n for n, v in known.items() if v >= cut - TIE}, cut


def vote(models: Mapping[str, Scores], quantile: float, wanted: int) -> dict[str, Any]:
    """Rule R5: the same number of votes is needed however many models may vote."""
    tops, cuts = {}, {}
    for model, scores in models.items():
        tops[model], cuts[model] = top_group(scores, quantile)
    names = sorted({n for scores in models.values() for n in scores})
    count = {n: sum(n in t for t in tops.values()) for n in names}
    return {
        "votes": count,
        "leading": [n for n in names if models and count[n] >= wanted],
        "voters": sorted(models),
        "needed": wanted,
        "cuts": cuts,
    }
