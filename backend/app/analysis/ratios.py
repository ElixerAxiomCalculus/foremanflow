from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

import numpy as np

from app.analysis.panel import Panel
from app.contracts import CompanyProfile
from app.nlp.quantities import convert_money

Values = Mapping[str, Any]


def term_sum(values: Values, terms: Mapping[str, float]) -> float | None:
    """Weighted sum, or None when any figure is missing."""
    total = 0.0
    for name, weight in terms.items():
        value = values.get(name)
        if value is None or not math.isfinite(float(value)):
            return None
        total += weight * float(value)
    return total


def ratio(values: Values, spec: Mapping[str, Any], scale: Mapping[str, float]) -> float | None:
    over, under = term_sum(values, spec["over"]), term_sum(values, spec["under"])
    return scale[spec["unit"]] * over / under if over is not None and under is not None and under > 0 else None


def weighted_percentile(value: float, others: np.ndarray, weights: np.ndarray) -> float:
    """Share of peer weight below the value; ties count half."""
    below = weights[others < value].sum() + 0.5 * weights[others == value].sum()
    return float(100 * below / weights.sum())


def weighted_median(values: np.ndarray, weights: np.ndarray) -> float:
    order = np.argsort(values, kind="stable")
    reach = np.cumsum(weights[order]) - 0.5 * weights[order]
    return float(np.interp(0.5 * weights.sum(), reach, values[order]))


def size_band(sales: float, all_sales: np.ndarray, bands: Mapping[str, float]) -> str:
    """Small, mid_tier or large by the panel's own sales quantiles."""
    if sales <= np.quantile(all_sales, bands["small"]):
        return "small"
    return "mid_tier" if sales <= np.quantile(all_sales, bands["mid_tier"]) else "large"


def history(profile: CompanyProfile | None, unit: str) -> dict[str, dict[str, float]]:
    """Every actual year the company gave."""
    out: dict[str, dict[str, float]] = {}
    for f in profile.figures if profile else []:
        if f.status == "plan":
            continue
        try:
            out.setdefault(f.period, {})[f.field_id] = float(convert_money(f.value, f.unit, unit))
        except ValueError:
            continue
    return dict(sorted(out.items()))


def peer_rows(panel: Panel) -> list[dict[str, Any]]:
    return [{str(k): v for k, v in row.items()} for row in panel.frame().to_dict("records")]
