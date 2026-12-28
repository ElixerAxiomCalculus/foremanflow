"""Range directional model, which allows negative values."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import linprog


@dataclass
class DDFResult:
    status: str
    beta: float  # 0 = on the frontier; larger = further inside
    efficiency: float  # 1 - beta
    lambdas: np.ndarray
    input_targets: np.ndarray
    output_targets: np.ndarray


def range_directional(x0, y0, X_ref, Y_ref) -> DDFResult:
    x0, y0 = np.asarray(x0, float), np.asarray(y0, float)
    X_ref, Y_ref = np.asarray(X_ref, float), np.asarray(Y_ref, float)
    n, m = X_ref.shape
    s = Y_ref.shape[1]
    gx = np.maximum(x0 - np.minimum(X_ref.min(axis=0), x0), 0.0)
    gy = np.maximum(np.maximum(Y_ref.max(axis=0), y0) - y0, 0.0)

    # variables [beta, lambda]; maximise beta
    c = np.r_[-1.0, np.zeros(n)]
    A_ub = np.vstack(
        [
            np.c_[gx.reshape(-1, 1), X_ref.T],  # sum lambda x + beta gx <= x0
            np.c_[gy.reshape(-1, 1), -Y_ref.T],  # -sum lambda y + beta gy <= -y0
        ]
    )
    b_ub = np.r_[x0, -y0]
    A_eq = np.r_[0.0, np.ones(n)].reshape(1, -1)
    r = linprog(c, A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=[1.0], bounds=[(0, None)] + [(0, None)] * n, method="highs")
    if r.status != 0:
        nan = np.full(1, np.nan)
        return DDFResult("infeasible", np.nan, np.nan, np.array([]), nan, nan)
    beta = float(r.x[0])
    return DDFResult("optimal", beta, 1 - beta, r.x[1:], x0 - beta * gx, y0 + beta * gy)
