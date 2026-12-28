"""Synthetic industry with a known frontier."""

from __future__ import annotations

import numpy as np
import pandas as pd

INPUTS = ["materials_cost", "employee_cost", "net_fixed_assets", "power_fuel"]
OUTPUT = "net_sales"


def make_industry(
    n: int = 60, sigma_u: float = 0.3, sigma_v: float = 0.08, seed: int = 42
) -> tuple[pd.DataFrame, np.ndarray]:
    rng = np.random.default_rng(seed)
    scale = rng.lognormal(mean=4.0, sigma=0.8, size=n)  # firm size
    shares = np.array([0.55, 0.15, 0.25, 0.05])
    X = scale[:, None] * shares * rng.lognormal(0, 0.25, size=(n, 4))
    alpha = np.array([0.55, 0.15, 0.15, 0.05])  # sum 0.9: decreasing RTS
    u = np.abs(rng.normal(0, sigma_u, n))
    v = rng.normal(0, sigma_v, n)
    y = 5.8 * np.prod(X**alpha, axis=1) * np.exp(v - u)
    df = pd.DataFrame(X, columns=INPUTS)
    df[OUTPUT] = y
    df.index = [f"FIRM_{i:02d}" for i in range(n)]
    df.index.name = "firm_id"
    return df, np.exp(-u)
