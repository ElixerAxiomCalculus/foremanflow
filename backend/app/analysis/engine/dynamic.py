"""Order-m scores, Malmquist index and a time-varying StoNED."""

from __future__ import annotations

import numpy as np

from .fast import theta
from .stoned import cnls_log


def order_m(x0, y0, X, Y, m=20, count=200, seed=0) -> float:
    """Expected input score against m random firms with at least this output (Cazals et al. 2002)."""
    able = X[(Y >= y0).all(axis=1)]
    if not len(able):
        return float("nan")
    rng = np.random.default_rng(seed)
    picks = able[rng.integers(0, len(able), size=(count, m))]
    return float((picks / x0).max(axis=2).min(axis=1).mean())


def malmquist(x1, y1, X1, Y1, x2, y2, X2, Y2) -> dict:
    """Productivity change between two years split into catch-up and frontier shift."""
    own1, own2 = theta(x1, y1, X1, Y1, "crs"), theta(x2, y2, X2, Y2, "crs")
    late1, late2 = theta(x2, y2, X1, Y1, "crs"), theta(x1, y1, X2, Y2, "crs")
    catch_up = own2 / own1
    shift = float(np.sqrt((late1 / own2) * (own1 / late2)))
    return {"index": catch_up * shift, "catch_up": catch_up, "frontier_shift": shift}


def dynamic_stoned(X, y, firm, year) -> dict:
    """Concave frontier with a common time trend, then firm paths of inefficiency over time."""
    X, y = np.asarray(X, float), np.log(np.asarray(y, float))
    t = np.asarray(year, float) - min(year)
    trend, line = 0.0, None
    # Alternate between the concave fit and the common trend until both settle.
    for _ in range(25):
        line, status = cnls_log(X, np.exp(y - trend * t), start=line)
        fitted = np.log(line)
        new = float(np.sum(t * (y - fitted)) / np.sum(t * t)) if t.any() else 0.0
        if abs(new - trend) < 1e-5:
            break
        trend = new
    residual = y - trend * t - fitted
    level = residual.max()
    paths = {}
    for name in dict.fromkeys(firm):
        pick = np.array([f == name for f in firm])
        times, gap = t[pick], level - residual[pick]
        degree = min(2, len(set(times)) - 1)
        c = np.polyfit(times, gap, degree)[::-1] if degree else np.array([gap.mean()])
        coefficients = np.r_[c, np.zeros(3 - len(c))]
        u = np.clip(coefficients[0] + coefficients[1] * times + coefficients[2] * times**2, 0, None)
        paths[name] = {
            "a": float(coefficients[0]),
            "b": float(coefficients[1]),
            "c": float(coefficients[2]),
            "efficiency": [float(1 / (1 + v)) for v in u],
            "years": [int(v + min(year)) for v in times],
        }
    return {"trend": trend, "status": status, "paths": paths}
