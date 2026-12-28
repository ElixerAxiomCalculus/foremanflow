"""Input-oriented DEA with range-normalised slacks."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import linprog

TOL = 1e-7


@dataclass
class DEAResult:
    status: str  # "optimal" | "infeasible" | "error"
    theta: float = float("nan")
    lambdas: np.ndarray = field(default_factory=lambda: np.array([]))
    input_slacks: np.ndarray = field(default_factory=lambda: np.array([]))
    output_slacks: np.ndarray = field(default_factory=lambda: np.array([]))
    input_targets: np.ndarray = field(default_factory=lambda: np.array([]))
    output_targets: np.ndarray = field(default_factory=lambda: np.array([]))

    def peers(self, names=None, threshold: float = 1e-6) -> dict:
        idx = np.where(self.lambdas > threshold)[0]
        keys = [names[i] for i in idx] if names is not None else list(idx)
        return {k: float(self.lambdas[i]) for k, i in zip(keys, idx)}

    @property
    def efficient(self) -> bool:
        """Pareto-Koopmans efficient: theta = 1 and no slack."""
        return (
            self.status == "optimal"
            and abs(self.theta - 1) < 1e-6
            and np.all(self.input_slacks < 1e-6)
            and np.all(self.output_slacks < 1e-6)
        )


def _check(X: np.ndarray, Y: np.ndarray) -> None:
    if X.ndim != 2 or Y.ndim != 2 or X.shape[0] != Y.shape[0]:
        raise ValueError("X and Y must be 2-D with the same number of rows (DMUs).")
    if np.any(X < 0) or np.any(Y < 0):
        raise ValueError("Radial DEA needs non-negative data; use ddf.range_directional for negatives.")


def dea_input(x0, y0, X_ref, Y_ref, rts: str = "vrs") -> DEAResult:
    """Score one DMU (x0, y0) against reference set (X_ref, Y_ref)."""
    x0, y0 = np.asarray(x0, float), np.asarray(y0, float)
    X_ref, Y_ref = np.asarray(X_ref, float), np.asarray(Y_ref, float)
    _check(X_ref, Y_ref)
    n, m = X_ref.shape
    s = Y_ref.shape[1]
    if rts not in ("vrs", "crs"):
        raise ValueError("rts must be 'vrs' or 'crs'")

    # Phase 1: variables [theta, lambda_1..n]
    c = np.r_[1.0, np.zeros(n)]
    A_ub = np.vstack(
        [
            np.c_[-x0.reshape(-1, 1), X_ref.T],  # sum lambda x - theta x0 <= 0
            np.c_[np.zeros((s, 1)), -Y_ref.T],  # -sum lambda y <= -y0
        ]
    )
    b_ub = np.r_[np.zeros(m), -y0]
    A_eq = np.r_[0.0, np.ones(n)].reshape(1, -1) if rts == "vrs" else None
    b_eq = np.array([1.0]) if rts == "vrs" else None
    bounds = [(None, None)] + [(0, None)] * n
    r1 = linprog(c, A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=b_eq, bounds=bounds, method="highs")
    if r1.status == 2:
        return DEAResult(status="infeasible")
    if r1.status != 0:
        return DEAResult(status="error")
    theta = float(r1.x[0])

    # Phase 2: variables [lambda (n), s_minus (m), s_plus (s)], theta fixed.
    rx = np.ptp(X_ref, axis=0)
    rx[rx == 0] = 1.0
    ry = np.ptp(Y_ref, axis=0)
    ry[ry == 0] = 1.0
    c2 = np.r_[np.zeros(n), -1.0 / rx, -1.0 / ry]
    A_eq2 = [np.c_[X_ref.T, np.eye(m), np.zeros((m, s))], np.c_[Y_ref.T, np.zeros((s, m)), -np.eye(s)]]
    b_eq2 = [theta * x0, y0]
    if rts == "vrs":
        A_eq2.append(np.r_[np.ones(n), np.zeros(m + s)].reshape(1, -1))
        b_eq2.append(np.array([1.0]))
    r2 = linprog(
        c2,
        A_eq=np.vstack(A_eq2),
        b_eq=np.concatenate(b_eq2),
        bounds=[(0, None)] * (n + m + s),
        method="highs",
    )
    if r2.status != 0:  # numerical edge case: fall back to phase-1 lambdas, zero slack
        lam, sm, sp = r1.x[1:], np.zeros(m), np.zeros(s)
    else:
        lam, sm, sp = r2.x[:n], r2.x[n : n + m], r2.x[n + m :]
    sm[sm < TOL] = 0.0
    sp[sp < TOL] = 0.0
    lam[lam < TOL] = 0.0
    return DEAResult(
        status="optimal",
        theta=theta,
        lambdas=lam,
        input_slacks=sm,
        output_slacks=sp,
        input_targets=theta * x0 - sm,
        output_targets=y0 + sp,
    )


def dea_all(X, Y, rts: str = "vrs") -> list[DEAResult]:
    """Score every DMU against the full set (diagnostic mode)."""
    X, Y = np.asarray(X, float), np.asarray(Y, float)
    return [dea_input(X[j], Y[j], X, Y, rts) for j in range(X.shape[0])]


def scale_efficiency(X, Y) -> np.ndarray:
    """CRS score / VRS score. Values < 1 mean the firm operates at the wrong size."""
    crs = np.array([r.theta for r in dea_all(X, Y, "crs")])
    vrs = np.array([r.theta for r in dea_all(X, Y, "vrs")])
    return crs / vrs
