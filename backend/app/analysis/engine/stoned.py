"""StoNED for one output (Kuosmanen and Kortelainen 2012)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import clarabel
import cvxpy as cp
import numpy as np
from scipy import sparse
from scipy.stats import norm


@dataclass
class StoNEDResult:
    fitted: np.ndarray  # CNLS conditional-mean fit
    frontier: np.ndarray  # fitted shifted by E[u]; in output units
    sigma_u: float
    sigma_v: float
    expected_u: np.ndarray
    efficiency: np.ndarray  # 1 - E[u|e] / frontier
    wrong_skew: bool
    solver_status: str  # "optimal" or "optimal_inaccurate" (treat with caution)


SOLVERS: tuple[tuple[Any, dict[str, Any]], ...] = (
    (cp.CLARABEL, {}),
    (cp.OSQP, {"eps_abs": 1e-7, "eps_rel": 1e-7, "max_iter": 400000}),
    (cp.SCS, {"eps": 1e-7, "max_iters": 200000}),
)
ALL_PAIRS = 60
NEIGHBOURS = 12
WORST = 12
Fit = tuple[np.ndarray, np.ndarray, np.ndarray, str]


class _Concave:
    """Least squares over rising concave functions; large panels start with few shape constraints and add those broken."""

    def __init__(self, X: np.ndarray) -> None:
        self.X, self.n = X, len(X)
        gap = ((X[:, None] - X[None]) ** 2).sum(axis=2)
        near = np.argsort(gap, axis=1, kind="stable")
        near = near if self.n <= ALL_PAIRS else near[:, : NEIGHBOURS + 1]
        self.kept = np.zeros((self.n, self.n), dtype=bool)
        np.put_along_axis(self.kept, near, True, axis=1)
        np.fill_diagonal(self.kept, False)

    def fit(self, weight: np.ndarray, target: np.ndarray, floor: float = -np.inf) -> Fit:
        """Minimise the sum of (weight * f - target) squared."""
        while True:
            f, a, b, status = self._direct(weight, target, floor) or self._fallback(weight, target, floor)
            over = f[:, None] - (a + self.X @ b.T)
            worst = np.argsort(-over, axis=1, kind="stable")[:, :WORST]
            broken = np.zeros_like(self.kept)
            np.put_along_axis(broken, worst, True, axis=1)
            broken &= (over > 1e-7 * max(1.0, float(np.abs(f).max()))) & ~self.kept
            if not broken.any():
                return f, a, b, status
            self.kept |= broken

    def _direct(self, weight: np.ndarray, target: np.ndarray, floor: float) -> Fit | None:
        """One sparse quadratic programme in f, a and b."""
        n, m = self.X.shape
        i, h = np.nonzero(self.kept)
        k, size, each = len(i), n * (2 + m), np.arange(n)
        slope = 2 * n + np.arange(n * m)

        def plane(rows: np.ndarray, at: np.ndarray) -> sparse.csc_matrix:
            """Rows f_i - a_h - b_h x_i."""
            r, one = np.arange(len(rows)), np.ones(len(rows))
            values = np.r_[one, -one, -self.X[rows].ravel()]
            columns = np.r_[rows, n + at, (2 * n + at[:, None] * m + np.arange(m)).ravel()]
            return sparse.csc_matrix((values, (np.r_[r, r, np.repeat(r, m)], columns)), (len(rows), size))

        parts = [
            plane(each, each),
            plane(i, h),
            sparse.csc_matrix((-np.ones(n * m), (slope - 2 * n, slope)), (n * m, size)),
        ]
        bound = np.zeros(n + k + n * m)
        if np.isfinite(floor):
            parts.append(sparse.csc_matrix((-np.ones(n), (each, each)), (n, size)))
            bound = np.r_[bound, np.full(n, -floor)]
        settings = clarabel.DefaultSettings()
        settings.verbose, settings.max_threads, settings.direct_solve_method = False, 1, "qdldl"
        cones = [clarabel.ZeroConeT(n), clarabel.NonnegativeConeT(len(bound) - n)]
        square = sparse.csc_matrix((2 * weight**2, (each, each)), (size, size))
        linear = np.r_[-2 * weight * target, np.zeros(size - n)]
        found = clarabel.DefaultSolver(
            square, linear, sparse.vstack(parts, format="csc"), bound, cones, settings
        ).solve()
        if found.status != clarabel.SolverStatus.Solved:
            return None
        x = np.array(found.x)
        return x[:n], x[n : 2 * n], x[2 * n :].reshape(n, m), "optimal"

    def _fallback(self, weight: np.ndarray, target: np.ndarray, floor: float) -> Fit:
        """The same programme through each solver in turn."""
        a, b = cp.Variable(self.n), cp.Variable(self.X.shape, nonneg=True)
        f = a + cp.sum(cp.multiply(b, self.X), axis=1)
        i, h = np.nonzero(self.kept)
        rules = [f[i] <= a[h] + cp.sum(cp.multiply(b[h], self.X[i]), axis=1)]
        if np.isfinite(floor):
            rules.append(f >= floor)
        prob = cp.Problem(cp.Minimize(cp.sum_squares(cp.multiply(weight, f) - target)), rules)
        best: Fit | None = None
        for solver, opts in SOLVERS:
            try:
                prob.solve(solver=solver, **opts)
            except cp.SolverError:
                continue
            if prob.status == "optimal" or (prob.status == "optimal_inaccurate" and best is None):
                best = (np.asarray(f.value), np.asarray(a.value), np.asarray(b.value), str(prob.status))
            if prob.status == "optimal":
                break
        if best is None:
            raise RuntimeError(f"CNLS failed with every solver (last status: {prob.status})")
        return best


def _scaled(X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    scale = X.std(axis=0)
    scale[scale == 0] = 1.0
    return X / scale, scale


def cnls(X, y) -> tuple[np.ndarray, np.ndarray, np.ndarray, str]:
    """Additive form: y = f(x) + e."""
    X, y = np.asarray(X, float), np.asarray(y, float).ravel()
    Xs, scale = _scaled(X)
    y_mu, y_sd = y.mean(), (y.std() or 1.0)
    fit, a, b, status = _Concave(Xs).fit(np.ones(len(y)), (y - y_mu) / y_sd)
    return fit * y_sd + y_mu, a * y_sd + y_mu, b * y_sd / scale, status


def cnls_log(X, y, start=None, tol: float = 1e-9, rounds: int = 100) -> tuple[np.ndarray, str]:
    """Multiplicative form: ln y = ln f(x) + e with f itself concave, by Gauss-Newton steps."""
    X, y = np.asarray(X, float), np.asarray(y, float).ravel()
    unit = float(np.exp(np.log(y).mean()))
    ys, shape = y / unit, _Concave(_scaled(X)[0])
    floor = 1e-3 * float(ys.min())
    f = np.ones(len(y)) if start is None else np.asarray(start, float) / unit

    def loss(g: np.ndarray) -> float:
        return float(np.sum(np.log(ys / g) ** 2))

    now, status = loss(f), "optimal"
    for _ in range(rounds):
        new, _, _, status = shape.fit(1 / f, 1 + np.log(ys / f), floor)
        new, step = np.maximum(new, floor), 1.0
        while step > 1e-6 and loss(f + step * (new - f)) > now:
            step /= 2
        before = now
        if step > 1e-6:
            f = f + step * (new - f)
            now = loss(f)
        if before - now <= tol * max(1e-6, before):
            return f * unit, status
    return f * unit, "optimal_inaccurate"


def stoned(X, y, model: str = "multiplicative") -> StoNEDResult:
    y = np.asarray(y, float).ravel()
    if model not in ("multiplicative", "additive"):
        raise ValueError("model must be 'multiplicative' or 'additive'")
    if model == "multiplicative":
        if np.any(y <= 0):
            raise ValueError("Multiplicative StoNED needs a strictly positive output.")
        fitted, solver_status = cnls_log(X, y)
        y, fitted = np.log(y), np.log(fitted)
    else:
        fitted, _, _, solver_status = cnls(X, y)
    e = y - fitted
    m2 = np.mean((e - e.mean()) ** 2)
    m3 = np.mean((e - e.mean()) ** 3)
    c = np.sqrt(2 / np.pi) * (1 - 4 / np.pi)  # negative constant
    wrong_skew = m3 >= 0
    su = 0.0 if wrong_skew else float((m3 / c) ** (1 / 3))
    sv2 = m2 - ((np.pi - 2) / np.pi) * su**2
    if sv2 <= 0:  # all dispersion attributed to u
        sv2 = 1e-12
    sv = float(np.sqrt(sv2))
    mu = su * np.sqrt(2 / np.pi)
    frontier = fitted + mu
    if su == 0:
        Eu = np.zeros_like(y)
    else:
        eps = e - mu
        sig2 = su**2 + sv**2
        mu_star = -eps * su**2 / sig2
        s_star = su * sv / np.sqrt(sig2)
        z = mu_star / s_star
        Eu = mu_star + s_star * np.exp(norm.logpdf(z) - norm.logcdf(z))  # stable Mills ratio
    if model == "multiplicative":
        eff = np.exp(-Eu)
        fitted, frontier = np.exp(fitted), np.exp(frontier)
    else:
        eff = 1 - Eu / frontier
    return StoNEDResult(fitted, frontier, su, sv, Eu, eff, bool(wrong_skew), solver_status)
