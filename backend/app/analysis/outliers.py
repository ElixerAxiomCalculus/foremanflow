from __future__ import annotations

import warnings

import numpy as np
from sklearn.covariance import MinCovDet
from sklearn.ensemble import IsolationForest

from app.analysis.engine.fast import scores


def forest_scores(logs: np.ndarray, seed: int) -> np.ndarray:
    """Isolation-forest score; lower means easier to separate."""
    found: np.ndarray = IsolationForest(random_state=seed, n_estimators=200).fit(logs).score_samples(logs)
    return found


def ratio_outliers(ratios: np.ndarray, limit: float, forest_min: int, seed: int) -> np.ndarray:
    """Robust distance of log cost shares; a forest must agree when there are enough rows."""
    logs = np.log(ratios)
    n, p = logs.shape
    if n < 6:
        return np.zeros(n, bool)
    middle = np.median(logs, axis=0)
    spread = 1.4826 * np.median(np.abs(logs - middle), axis=0)
    marginal = np.max(np.abs(logs - middle) / np.where(spread > 1e-9, spread, np.inf), axis=1)
    distance = marginal
    if n >= 5 * p:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            distance = np.maximum(marginal, np.sqrt(MinCovDet(random_state=seed).fit(logs).mahalanobis(logs) / p))
    flagged: np.ndarray = distance > limit
    if n >= forest_min:
        depth = forest_scores(logs, seed)
        flagged &= depth < np.quantile(depth, 0.1)
    return flagged


def frontier_influence(X: np.ndarray, Y: np.ndarray) -> np.ndarray:
    """Mean change of the other scores when one best-practice row is left out."""
    base = scores(X, Y)
    out = np.zeros(len(X))
    for i in np.flatnonzero(base > 1 - 1e-6):
        keep = np.arange(len(X)) != i
        out[i] = float(np.nanmean(np.abs(scores(X[keep], Y[keep]) - base[keep])))
    return out
