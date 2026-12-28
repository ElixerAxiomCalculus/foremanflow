from __future__ import annotations

from typing import Any

import numpy as np

from app.analysis.market import home_sales, index_series, market_totals
from app.analysis.panel import PANEL_READS, load_panel
from app.analysis.ratios import history
from app.contracts import AnalysisResult, Fact, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.nlp.periods import year_number


def share_range(sales: tuple[float, float], total: tuple[float, float]) -> tuple[float, float]:
    """Interval division: smallest sales over the largest market, and the reverse."""
    return min(1.0, sales[0] / total[1]), min(1.0, sales[1] / total[0])


def concentration(shares: list[tuple[float, float]]) -> tuple[float, float]:
    """HHI on the 0 to 10,000 scale; the part nobody reported lies between many small firms and one."""
    low, high = (np.array([s[i] for s in shares]) for i in (0, 1))
    if low.sum() >= 1:
        return float(1e4 * np.sum((low / low.sum()) ** 2)), 1e4
    rest = 1 - low.sum()
    return float(1e4 * np.sum(low**2)), float(min(1e4, 1e4 * (np.sum(high**2) + rest**2)))


def share_trend(rows: dict[int, tuple[float, float]]) -> str:
    """Direction is stated only when the first and last ranges do not touch."""
    if len(rows) < 2:
        return "one year only"
    first, last = rows[min(rows)], rows[max(rows)]
    return "rising" if last[0] > first[1] else ("falling" if last[1] < first[0] else "no clear change")


class ShareAndConcentrationEngine(BaseAgent):
    manifest = manifest("M19.1", "Share and Concentration Engine", "engine", f"{PANEL_READS} Fact", "AnalysisResult")
    sub_agents = {"Market-share range": share_range, "HHI": concentration, "Share trend": share_trend}

    async def run(self, task: Task, ctx: Context) -> Result:
        profile, panel, facts = ctx.profile(), load_panel(ctx), ctx.read(Fact)
        rule = ctx.config.get("analysis", "market")
        unit = ctx.config.get("variables", "canonical_unit")
        rates = index_series(facts, ctx.config.get("analysis", "series", "exchange_rate"))
        totals = market_totals(facts, rule, unit, rates)
        if not totals:
            return Result.missing("defensible market total, so no share figure is given")
        if profile is None:
            return Result.missing("company profile")
        sales, export_known = home_sales(
            profile, {p: v["net_sales"] for p, v in history(profile, unit).items() if v.get("net_sales", 0) > 0}
        )
        company = {
            y: share_range(sales[y], (t["low"], t["high"])) for y, t in totals.items() if y in sales and t["low"] > 0
        }
        warnings = [] if export_known else ["The export share is unknown, so all sales count as home sales."]
        year = max(company) if company else max(totals)
        total = (totals[year]["low"], totals[year]["high"])
        peers: dict[str, tuple[float, float]] = {}
        if panel is not None:
            for i, firm in enumerate(panel.firms):
                if year_number(panel.years[i]) == year:
                    whole = float(panel.Y[i, 0])
                    peers[firm] = share_range((whole, whole), total)
        # The company's own sales are part of the market it is measured in.
        shares = [*peers.values(), *([company[year]] if year in company else [])]
        values: dict[str, Any] = {
            "company": {"low": company[year][0], "high": company[year][1], "year": year} if year in company else None,
            "by_year": {str(y): list(v) for y, v in company.items()},
            "trend": share_trend(company),
            "peers": {k: list(v) for k, v in peers.items()},
            "hhi": list(concentration(shares)) if len(shares) >= 2 else None,
            "total": {"low": total[0], "high": total[1], "year": year, "unit": unit},
        }
        if peers:
            warnings.append(
                "Peer shares use total sales, exports and other products included, so they can be too high."
            )
        if not company:
            warnings.append("No market total for a year in which the company's sales are known.")
        intervals = {"company": company[year]} if year in company else {}
        return Result.of(
            [
                AnalysisResult(
                    module="M19",
                    agent_id="M19.1",
                    topic="market_share",
                    seed=ctx.seed,
                    values=values,
                    intervals=intervals,
                    warnings=warnings,
                    references=[t["record"] for t in totals.values()],
                )
            ]
        )
