from __future__ import annotations

from typing import Any

import numpy as np

from app.analysis.market import home_sales, index_series, market_totals
from app.analysis.panel import PANEL_READS, Panel, load_panel
from app.analysis.ratios import history
from app.analysis.series import Series
from app.contracts import AnalysisResult, ControlNote, Fact, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.nlp.periods import year_number


def market_growth(panel: Panel, first: str, last: str) -> float | None:
    """Log change of the summed sales of peers present in both years."""
    sales: dict[str, dict[str, float]] = {first: {}, last: {}}
    for firm, year, y in zip(panel.firms, panel.years, panel.Y[:, 0], strict=True):
        if year in sales and y > 0:
            sales[year][firm] = float(y)
    both = sales[first].keys() & sales[last].keys()
    if not both:
        return None
    return float(np.log(sum(sales[last][f] for f in both) / sum(sales[first][f] for f in both)))


def price_effect(prices: Series | None, first: str, last: str, month: int) -> float | None:
    if prices is None:
        return None
    a, b = prices.fiscal(first, month), prices.fiscal(last, month)
    return float(np.log(b / a)) if a and b else None


def share_gain(own: float, market: float) -> float:
    """What is left of the company's growth after the market's."""
    return own - market


class GrowthDecomposer(BaseAgent):
    manifest = manifest("M19.3", "Growth Decomposer", "engine", f"{PANEL_READS} Fact ControlNote", "AnalysisResult")
    sub_agents = {"Market growth": market_growth, "Share gain": share_gain, "Price effect": price_effect}

    async def run(self, task: Task, ctx: Context) -> Result:
        profile, panel, facts = ctx.profile(), load_panel(ctx), ctx.read(Fact)
        unit = ctx.config.get("variables", "canonical_unit")
        own = {p: v["net_sales"] for p, v in history(profile, unit).items() if v.get("net_sales", 0) > 0}
        if profile is None or len(own) < 2:
            return Result.missing("company sales for two years")
        first, last = min(own), max(own)
        rules = ctx.config.load("analysis")
        prices = index_series(facts, rules["series"]["price_index"])
        price = price_effect(prices, first, last, rules["quality"]["base_month"])
        rates = index_series(facts, rules["series"]["exchange_rate"])
        totals = market_totals(facts, rules["market"], unit, rates)
        ends = [totals.get(year_number(p)) for p in (first, last)]
        basis, market = "peer panel", None
        growth = float(np.log(own[last] / own[first]))
        if ends[0] and ends[1]:
            basis = "market estimates"
            market = float(np.log((ends[1]["low"] + ends[1]["high"]) / (ends[0]["low"] + ends[0]["high"])))
            home, _ = home_sales(profile, own)
            growth = float(np.log(home[year_number(last)][0] / home[year_number(first)][0]))
        elif panel is not None and (real := market_growth(panel, first, last)) is not None:
            notes = [n for n in ctx.read(ControlNote) if n.topic == "normalisation"]
            deflated = bool(notes) and notes[-1].values["price_base"] != "nominal"
            if not deflated or price is not None:
                market = real + (price or 0.0 if deflated else 0.0)
        if market is None:
            return Result.missing("market or peer sales for the same two years")
        values: dict[str, Any] = {
            "from": first,
            "to": last,
            "growth": growth,
            "market": market - (price or 0.0),
            "price": price,
            "share": share_gain(growth, market),
            "basis": basis,
        }
        warnings = []
        if price is None:
            warnings.append("No price index, so market growth includes price changes.")
        if basis == "peer panel":
            warnings.append("The market is the sum of the peers in the panel, not the whole market.")
        return Result.of(
            [
                AnalysisResult(
                    module="M19",
                    agent_id="M19.3",
                    topic="growth_split",
                    snapshot_id=panel.snapshot.snapshot_id if panel else None,
                    seed=ctx.seed,
                    values=values,
                    warnings=warnings,
                    references=[profile.id, *([panel.snapshot.id] if panel else [])],
                )
            ]
        )
