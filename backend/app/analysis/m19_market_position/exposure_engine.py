from __future__ import annotations

from typing import Any

import numpy as np

from app.analysis.market import index_series
from app.analysis.own_figures import own_number
from app.analysis.panel import PANEL_READS, load_panel
from app.contracts import AnalysisResult, Fact, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def dependence(share: float | None, table: dict[str, float]) -> str:
    if share is None:
        return "unknown"
    return "high" if share >= table["high"] else ("medium" if share >= table["medium"] else "low")


def supplier_dependence(top: float | None, imported: float | None, table: dict[str, float]) -> dict[str, Any]:
    return {
        "largest_supplier": {"share": top, "level": dependence(top, table)},
        "imported": {"share": imported, "level": dependence(imported, table)},
    }


def customer_concentration(top: float | None, table: dict[str, float]) -> dict[str, Any]:
    return {"largest_customer": {"share": top, "level": dependence(top, table)}}


def price_shock(
    materials: float, imported: float, sd: tuple[float, float], passed: tuple[float, float], draws: int, seed: int
) -> dict[str, float]:
    """Change of the operating margin, in points of sales, after a year of price moves."""
    rng = np.random.default_rng(seed)
    material = rng.normal(0, sd[0], draws)
    exchange = rng.normal(0, sd[1], draws)
    cost = materials * ((1 + material) * (1 + imported * exchange) - 1)
    revenue = cost * rng.uniform(*passed, draws)
    # Passing a cost on also raises sales, the base of the margin.
    change = 100 * ((1 - materials - cost + revenue) / (1 + revenue) - (1 - materials))
    low, middle, high = np.quantile(change, [0.05, 0.5, 0.95])
    return {"low": float(low), "median": float(middle), "high": float(high)}


def spread_of(changes: list[float]) -> float | None:
    return float(np.std(changes[-15:], ddof=1) / 100) if len(changes) >= 6 else None


class ExposureEngine(BaseAgent):
    manifest = manifest("M19.4", "Exposure Engine", "engine", f"{PANEL_READS} Fact", "AnalysisResult")
    sub_agents = {
        "Supplier dependence": supplier_dependence,
        "Input-price shock": price_shock,
        "Customer concentration": customer_concentration,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        profile, panel = ctx.profile(), load_panel(ctx)
        if profile is None:
            return Result.missing("company profile")
        rule = ctx.config.get("analysis", "market")
        shares = {k: own_number(profile, k) for k in ("top_supplier_share", "imported_share", "top_customer_share")}
        values: dict[str, Any] = supplier_dependence(
            shares["top_supplier_share"], shares["imported_share"], rule["dependence"]
        ) | customer_concentration(shares["top_customer_share"], rule["dependence"])
        main = panel.main() if panel else None
        figures = main[1].values if main else {}
        warnings = []
        intervals = {}
        if figures.get("net_sales", 0) > 0 and figures.get("materials_cost", 0) > 0:
            shocks, facts = rule["shocks"], ctx.read(Fact)
            sources = {}
            spreads = []
            for name, code in (("material", "price_index"), ("exchange", "exchange_rate")):
                series = index_series(facts, ctx.config.get("analysis", "series", code))
                known = series.values if series else {}
                steps = [100 * (known[y] / known[y - 1] - 1) for y in sorted(known) if known.get(y - 1)]
                measured = spread_of(steps)
                sources[name] = "past yearly changes" if measured is not None else "assumed"
                spreads.append(measured if measured is not None else shocks[f"{name}_sd"])
            shock = price_shock(
                figures["materials_cost"] / figures["net_sales"],
                (shares["imported_share"] or 0) / 100,
                (spreads[0], spreads[1]),
                tuple(shocks["pass_through"]),
                shocks["draws"],
                ctx.seed,
            )
            values["price_shock"] = shock | {"spreads": spreads, "sources": sources}
            values["pass_through"] = shocks["pass_through"]
            intervals["margin_change"] = (shock["low"], shock["high"])
            warnings.append("The share of a cost change that customers accept is an assumption, not a measured value.")
            warnings += [
                f"The {k} price swing is an assumption, because no price history is stored."
                for k, v in sources.items()
                if v == "assumed"
            ]
        elif all(v is None for v in shares.values()):
            return Result.missing("material cost or dependence shares")
        return Result.of(
            [
                AnalysisResult(
                    module="M19",
                    agent_id="M19.4",
                    topic="exposure",
                    seed=ctx.seed,
                    values=values,
                    intervals=intervals,
                    warnings=warnings,
                    references=[profile.id],
                )
            ]
        )
