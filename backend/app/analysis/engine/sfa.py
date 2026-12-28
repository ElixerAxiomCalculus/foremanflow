"""Production SFA with half-normal inefficiency, by maximum likelihood."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations_with_replacement

import numpy as np
from scipy.optimize import minimize
from scipy.stats import norm, skew


@dataclass
class SFAResult:
    converged: bool
    beta: np.ndarray
    sigma_u: float
    sigma_v: float
    efficiency: np.ndarray
    loglik: float
    wrong_skew: bool  # OLS residuals skewed the wrong way: no inefficiency identified
    terms: list[str]


def _design(lnX: np.ndarray, form: str, names: list[str]) -> tuple[np.ndarray, list[str]]:
    cols, terms = [np.ones(lnX.shape[0])], ["const"]
    for k in range(lnX.shape[1]):
        cols.append(lnX[:, k])
        terms.append(f"ln {names[k]}")
    if form == "translog":
        for i, j in combinations_with_replacement(range(lnX.shape[1]), 2):
            f = 0.5 if i == j else 1.0
            cols.append(f * lnX[:, i] * lnX[:, j])
            terms.append(f"ln {names[i]} x ln {names[j]}")
    return np.column_stack(cols), terms


def sfa_halfnormal(X, y, form: str = "cobb-douglas", names=None) -> SFAResult:
    X, y = np.asarray(X, float), np.asarray(y, float).ravel()
    if np.any(X <= 0) or np.any(y <= 0):
        raise ValueError("SFA in logs needs strictly positive inputs and output.")
    names = names or [f"x{k}" for k in range(X.shape[1])]
    Z, terms = _design(np.log(X), form, names)
    ly = np.log(y)
    n, k = Z.shape

    b_ols, *_ = np.linalg.lstsq(Z, ly, rcond=None)
    e_ols = ly - Z @ b_ols
    wrong_skew = skew(e_ols) > 0

    def negll(p):
        b, ls, ll = p[:k], p[k], p[k + 1]
        sig, lam = np.exp(ls), np.exp(ll)
        e = ly - Z @ b
        return -np.sum(np.log(2) - ls + norm.logpdf(e / sig) + norm.logcdf(-lam * e / sig))

    s0 = np.std(e_ols)
    starts = [np.r_[b_ols, np.log(s0 * 1.2), np.log(l0)] for l0 in (0.5, 1.0, 2.0)]
    best = min((minimize(negll, s, method="BFGS") for s in starts), key=lambda r: r.fun)

    b, sig, lam = best.x[:k], np.exp(best.x[k]), np.exp(best.x[k + 1])
    su = sig * lam / np.sqrt(1 + lam**2)
    sv = sig / np.sqrt(1 + lam**2)
    e = ly - Z @ b
    mu_star = -e * su**2 / sig**2
    s_star = su * sv / sig
    eff = (norm.cdf(mu_star / s_star - s_star) / norm.cdf(mu_star / s_star)) * np.exp(-mu_star + s_star**2 / 2)
    return SFAResult(bool(best.success), b, float(su), float(sv), eff, float(-best.fun), bool(wrong_skew), terms)
