from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from typing import Any

import numpy as np
from scipy.stats import theilslopes

from app.analysis.panel import PANEL_READS, load_panel
from app.analysis.ratios import peer_rows, size_band, weighted_median, weighted_percentile
from app.contracts import AnalysisResult, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def peer_percentile(
    value: float, peers: Mapping[str, float | None], weights: Mapping[str, float]
) -> dict[str, Any] | None:
    """Rank among peers; every firm weighs the same however many years it has."""
    known = [n for n, v in peers.items() if v is not None]
    if len(known) < 3:
        return None
    v = np.array([peers[n] for n in known], float)
    w = np.array([weights[n] for n in known])
    return {"percentile": weighted_percentile(value, v, w), "median": weighted_median(v, w), "firm_years": len(known)}


def band_percentile(
    value: float,
    peers: Mapping[str, float | None],
    weights: Mapping[str, float],
    bands: Mapping[str, str],
    firms: Mapping[str, str],
    own: str,
    least: int,
) -> dict[str, Any] | None:
    """Rank inside the company's size band, only with enough firms."""
    inside = {n: v for n, v in peers.items() if bands.get(n) == own and v is not None}
    if len({firms[n] for n in inside}) < least:
        return None
    return peer_percentile(value, inside, weights)


def trend(series: Mapping[str, float | None], least: int) -> dict[str, float] | None:
    """Theil-Sen slope a year with its 95% range."""
    points = [(i, v) for i, v in enumerate(series[k] for k in sorted(series)) if v is not None]
    if len(points) < least:
        return None
    x, y = np.array(points, float).T
    slope = theilslopes(y, x)
    return {
        "slope": float(slope.slope),
        "low": float(slope.low_slope),
        "high": float(slope.high_slope),
        "years": len(points),
    }


class PercentileRanker(BaseAgent):
    manifest = manifest("M17.2", "Percentile Ranker", "engine", PANEL_READS + " AnalysisResult", "AnalysisResult")
    sub_agents = {"Peer percentile": peer_percentile, "Size-band percentile": band_percentile, "Trend": trend}

    async def run(self, task: Task, ctx: Context) -> Result:
        panel = load_panel(ctx)
        ratios = next((r for r in reversed(ctx.read(AnalysisResult)) if r.topic == "ratios"), None)
        if panel is None or ratios is None:
            return Result.missing("ratios")
        if not any(v is not None for v in ratios.values["company"].values()):
            return Result.missing("company ratios")
        table, bands = ctx.config.load("ratios"), ctx.config.get("analysis", "size_bands")
        count = Counter(panel.firms)
        weights = {n: 1 / count[f] for n, f in zip(panel.names, panel.firms, strict=True)}
        firms = dict(zip(panel.names, panel.firms, strict=True))
        sales = {
            n: float(r["net_sales"]) for n, r in zip(panel.names, peer_rows(panel), strict=True) if r.get("net_sales")
        }
        every = np.array(list(sales.values()))
        band_of = {n: size_band(s, every, bands) for n, s in sales.items()}
        main = panel.main()
        turnover = main[1].values.get("net_sales") if main else None
        own = size_band(turnover, every, bands) if turnover and len(every) else None
        rows: dict[str, Any] = {}
        for name, value in ratios.values["company"].items():
            if value is None:
                continue
            peers = {n: r.get(name) for n, r in ratios.values["peers"].items()}
            overall = peer_percentile(value, peers, weights)
            if overall is None:
                continue
            by_year: dict[str, list[float]] = {}
            for n, y in zip(panel.names, panel.years, strict=True):
                if (v := peers[n]) is not None:
                    by_year.setdefault(y, []).append(v)
            rows[name] = {
                "value": value,
                **overall,
                "better": table["ratios"][name]["better"],
                "size_band": band_percentile(value, peers, weights, band_of, firms, own, table["min_band_firms"])
                if own
                else None,
                "trend": trend(
                    {p: v.get(name) for p, v in ratios.values["company_years"].items()}, table["trend_years"]
                ),
                "peer_trend": trend({y: float(np.median(v)) for y, v in by_year.items()}, table["trend_years"]),
            }
        values = {"ratios": rows, "band": own, "units": ratios.values["units"], "labels": ratios.values["labels"]}
        return Result.of(
            [
                AnalysisResult(
                    module="M17",
                    agent_id="M17.2",
                    topic="percentiles",
                    snapshot_id=panel.snapshot.snapshot_id,
                    seed=ctx.seed,
                    values=values,
                    references=[ratios.id, panel.snapshot.id],
                )
            ]
        )
