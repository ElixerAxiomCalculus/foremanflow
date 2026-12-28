"""Synthetic industries with known efficiency, under several production shapes."""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

SHARES = np.array([0.55, 0.15, 0.25, 0.05])


def cobb_douglas(X: np.ndarray) -> np.ndarray:
    return 5.8 * np.prod(X ** np.array([0.55, 0.15, 0.15, 0.05]), axis=1)


def ces(X: np.ndarray) -> np.ndarray:
    """Inputs replace each other poorly (elasticity 0.5), decreasing returns."""
    return 4.0 * (((X / SHARES) ** -1.0) @ SHARES) ** -0.9


def translog(X: np.ndarray) -> np.ndarray:
    """Elasticities change with the input mix and with size."""
    z = np.log(X / SHARES / np.exp(4.0))
    a = np.array([0.52, 0.16, 0.16, 0.06])
    B = np.array(
        [[-0.10, 0.05, 0.03, 0.01], [0.05, -0.08, 0.02, 0.0], [0.03, 0.02, -0.07, 0.01], [0.01, 0.0, 0.01, -0.03]]
    )
    return 200.0 * np.exp(z @ a + 0.5 * np.einsum("ij,jk,ik->i", z, B, z))


def fixed_mix(X: np.ndarray) -> np.ndarray:
    """Leontief: the scarcest input sets output."""
    return 3.6 * (X / SHARES).min(axis=1) ** 0.92


SHAPES: dict[str, Callable[[np.ndarray], np.ndarray]] = {
    "cobb_douglas": cobb_douglas,
    "ces": ces,
    "translog": translog,
    "fixed_mix": fixed_mix,
}


def shaped_industry(
    shape: str, n: int = 40, sigma_u: float = 0.3, sigma_v: float = 0.08, seed: int = 0
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Inputs, output and true efficiency; draws follow the engine's own generator."""
    rng = np.random.default_rng(seed)
    scale = rng.lognormal(mean=4.0, sigma=0.8, size=n)
    X = scale[:, None] * SHARES * rng.lognormal(0, 0.25, size=(n, 4))
    u, v = np.abs(rng.normal(0, sigma_u, n)), rng.normal(0, sigma_v, n)
    return X, SHAPES[shape](X) * np.exp(v - u), np.exp(-u)
