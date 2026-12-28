"""Smoothed bootstrap for input-oriented DEA (Simar and Wilson 1998)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .dea import dea_input


@dataclass
class BootstrapResult:
    theta: np.ndarray  # original estimates
    theta_bc: np.ndarray  # bias-corrected
    bias: np.ndarray
    ci_low: np.ndarray
    ci_high: np.ndarray
    bandwidth: float
    B: int


def _bandwidth(theta: np.ndarray) -> float:
    refl = np.r_[theta, 2 - theta]
    q75, q25 = np.percentile(refl, [75, 25])
    spread = min(refl.std(ddof=1), (q75 - q25) / 1.34)
    if spread <= 0:
        spread = refl.std(ddof=1)
    return 0.9 * spread * len(refl) ** (-1 / 5)


def simar_wilson(X, Y, rts: str = "vrs", B: int = 1000, alpha: float = 0.05, seed: int = 0) -> BootstrapResult:
    X, Y = np.asarray(X, float), np.asarray(Y, float)
    n = X.shape[0]
    rng = np.random.default_rng(seed)
    theta = np.array([dea_input(X[j], Y[j], X, Y, rts).theta for j in range(n)])
    h = _bandwidth(theta)
    var_theta = theta.var(ddof=1) if theta.var(ddof=1) > 0 else 1.0

    boot = np.empty((B, n))
    for b in range(B):
        beta = rng.choice(theta, size=n, replace=True)
        tilde = beta + h * rng.standard_normal(n)
        tilde = np.where(tilde > 1, 2 - tilde, tilde)  # reflection
        star = beta.mean() + (tilde - beta.mean()) / np.sqrt(1 + h**2 / var_theta)
        star = np.clip(star, 1e-3, 1.0)
        X_star = X * (theta / star)[:, None]  # pseudo-sample
        boot[b] = [dea_input(X[j], Y[j], X_star, Y, rts).theta for j in range(n)]

    bias = boot.mean(axis=0) - theta
    diff = boot - theta
    lo_q, hi_q = np.percentile(diff, [100 * alpha / 2, 100 * (1 - alpha / 2)], axis=0)
    return BootstrapResult(
        theta, theta - bias, bias, np.clip(theta - hi_q, 0, None), np.minimum(theta - lo_q, 1.0), h, B
    )
