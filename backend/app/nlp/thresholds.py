from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

import numpy as np

Decision = Literal["accept", "review", "reject"]


@dataclass(frozen=True)
class Band:
    """Two cut-offs with an abstain band between them."""

    accept: float
    reject: float
    calibrated: bool = False

    def decide(self, score: float) -> Decision:
        if score >= self.accept:
            return "accept"
        return "reject" if score < self.reject else "review"


def band(table: dict[str, Any], name: str) -> Band:
    row = table["bands"][name]
    return Band(row["accept"], row["reject"], bool(row.get("calibrated", False)))


def calibrate(scores: list[float], labels: list[bool], precision: float = 0.9) -> Band:
    """Lowest accept cut-off that reaches the precision, with its mirror for rejects."""
    s, y = np.asarray(scores, float), np.asarray(labels, bool)
    if len(s) < 20 or y.all() or not y.any():
        raise ValueError("calibration needs at least 20 examples of both classes")
    cuts = np.unique(s)
    good = [c for c in cuts if y[s >= c].mean() >= precision]
    accept = float(min(good)) if good else float(cuts.max()) + 1e-6
    bad = [c for c in cuts if c <= accept and (s < c).any() and (~y[s < c]).mean() >= precision]
    return Band(accept, float(max(bad)) if bad else float(cuts.min()), True)
