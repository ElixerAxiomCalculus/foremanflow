"""Phase-one scores and bootstrap draws that can run in parallel."""

from __future__ import annotations

import numpy as np
from scipy.optimize import linprog

from .bootstrap import _bandwidth


def theta(x0, y0, X, Y, rts="vrs") -> float:
    """Radial input score only; NaN when the programme has no solution."""
    n, m = X.shape
    s = Y.shape[1]
    A = np.empty((m + s, n + 1))
    A[:m, 0], A[m:, 0] = -x0, 0.0
    A[:m, 1:], A[m:, 1:] = X.T, -Y.T
    vrs = rts == "vrs"
    r = linprog(
        np.r_[1.0, np.zeros(n)],
        A_ub=A,
        b_ub=np.r_[np.zeros(m), -y0],
        A_eq=np.r_[0.0, np.ones(n)].reshape(1, -1) if vrs else None,
        b_eq=[1.0] if vrs else None,
        bounds=[(0, None)] * (n + 1),
        method="highs-ds",
    )
    return float(r.x[0]) if r.status == 0 else float("nan")


def phi(x0, y0, X, Y) -> float:
    """Largest output multiple best practice reaches with these inputs."""
    n, m = X.shape
    A = np.vstack([np.c_[np.zeros(m), X.T], np.c_[y0, -Y.T]])
    r = linprog(
        np.r_[-1.0, np.zeros(n)],
        A_ub=A,
        b_ub=np.r_[x0, np.zeros(len(y0))],
        A_eq=np.r_[0.0, np.ones(n)].reshape(1, -1),
        b_eq=[1.0],
        bounds=[(0, None)] * (n + 1),
        method="highs-ds",
    )
    return float(r.x[0]) if r.status == 0 else float("nan")


def scores(X, Y, rts="vrs") -> np.ndarray:
    return np.array([theta(X[j], Y[j], X, Y, rts) for j in range(len(X))])


def draws(X, Y, base, count, seed, targets, rts="vrs") -> np.ndarray:
    """Smoothed bootstrap scores of the targets, one row per draw."""
    rng = np.random.default_rng(seed)
    h = _bandwidth(base)
    spread = base.var(ddof=1) or 1.0
    out = np.empty((count, len(targets)))
    for b in range(count):
        beta = rng.choice(base, size=len(base), replace=True)
        tilde = beta + h * rng.standard_normal(len(base))
        tilde = np.where(tilde > 1, 2 - tilde, tilde)
        star = np.clip(beta.mean() + (tilde - beta.mean()) / np.sqrt(1 + h**2 / spread), 1e-3, 1.0)
        pseudo = X * (base / star)[:, None]
        out[b] = [theta(x, y, pseudo, Y, rts) for x, y in targets]
    return out


def rts_draws(X, Y, base_crs, count, seed) -> np.ndarray:
    """Null distribution of the CRS to VRS ratio, for the returns-to-scale test."""
    rng = np.random.default_rng(seed)
    h = _bandwidth(base_crs)
    spread = base_crs.var(ddof=1) or 1.0
    out = np.empty(count)
    for b in range(count):
        beta = rng.choice(base_crs, size=len(base_crs), replace=True)
        tilde = beta + h * rng.standard_normal(len(base_crs))
        tilde = np.where(tilde > 1, 2 - tilde, tilde)
        star = np.clip(beta.mean() + (tilde - beta.mean()) / np.sqrt(1 + h**2 / spread), 1e-3, 1.0)
        pseudo = X * (base_crs / star)[:, None]
        out[b] = scores(pseudo, Y, "crs").sum() / scores(pseudo, Y, "vrs").sum()
    return out


def error_draws(X, Y, x0, y0, noise, count, seed, rts="vrs") -> np.ndarray:
    """Company score when every figure moves by a random measurement error."""
    rng = np.random.default_rng(seed)
    out = np.empty(count)
    for b in range(count):
        jitter = lambda a: a * np.exp(rng.normal(0, noise, a.shape))
        out[b] = theta(jitter(x0), jitter(y0), jitter(X), jitter(Y), rts)
    return out


def interval(draw, value, alpha=0.05) -> tuple[float, float, float]:
    """Bias-corrected score with its basic bootstrap interval."""
    good = draw[np.isfinite(draw)]
    if len(good) < 20 or not np.isfinite(value):
        return float("nan"), float("nan"), float("nan")
    low, high = np.percentile(good - value, [100 * alpha / 2, 100 * (1 - alpha / 2)])
    low, high = max(0.0, value - high), value - low
    # Rare extreme draws can move the mean past an end of the range.
    return float(np.clip(2 * value - good.mean(), low, high)), float(low), float(high)
