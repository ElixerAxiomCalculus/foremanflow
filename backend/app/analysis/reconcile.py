from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.stats import chi2


@dataclass(frozen=True)
class Checked:
    """Outcome of one reconciliation: the whole set and each figure."""

    statistic: float
    p_value: float
    failed: bool
    z: np.ndarray
    suspect: int | None


def covariance(rounding: np.ndarray, twins: list[tuple[int, int]], share: float = 0.05) -> np.ndarray:
    """Rounding variance; two prints of one figure share nearly all of it."""
    V = np.diag(rounding**2 / 12)
    for i, j in twins:
        if np.isclose(rounding[i], rounding[j]):
            V[i, j] = V[j, i] = rounding[i] * rounding[j] / 12 * (1 - share**2)
    return V


def reconcile(A: np.ndarray, x: np.ndarray, V: np.ndarray, level: float = 0.001) -> Checked:
    """Report equations 17 and 18; the adjustment only points to errors."""
    S = np.linalg.pinv(A @ V @ A.T, hermitian=True)
    gap = A @ x
    statistic = float(gap @ S @ gap)
    rank = int(np.linalg.matrix_rank(A))
    p = float(chi2.sf(statistic, rank))
    adjust = V @ A.T @ S @ gap
    spread = np.sqrt(np.clip(np.diag(V @ A.T @ S @ A @ V), 0, None))
    z = np.divide(np.abs(adjust), spread, out=np.zeros_like(adjust), where=spread > 1e-12)
    failed = p < level
    suspect = None
    if failed:
        order = np.argsort(-z)
        clear = len(z) == 1 or z[order[0]] > z[order[1]] * (1 + 1e-6)
        suspect = int(order[0]) if clear else None
    return Checked(statistic, p, failed, z, suspect)
