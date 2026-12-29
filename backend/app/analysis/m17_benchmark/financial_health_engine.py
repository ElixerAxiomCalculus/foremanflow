from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from typing import Any

import pandas as pd

from app.analysis.panel import PANEL_READS, Panel, load_panel
from app.analysis.ratios import Values, history, peer_rows, ratio
from app.contracts import AnalysisResult, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def with_ebitda(values: Values) -> dict[str, Any]:
    """EBITDA from its parts when it is not given."""
    row = dict(values)
    parts = row.get("operating_profit"), row.get("depreciation")
    if row.get("ebitda") is None and None not in parts:
        row["ebitda"] = float(parts[0]) + float(parts[1])  # type: ignore[arg-type]
    return row


def margin_volatility(years: Mapping[str, Values], table: Mapping[str, Any]) -> float | None:
    """Sample standard deviation of the margin over the years, in points."""
    rule = table["volatility"]
    margins = [ratio(v, table["ratios"][rule["ratio"]], table["scale"]) for v in years.values()]
    known = pd.Series([m for m in margins if m is not None], dtype=float)
    return float(known.std(ddof=1)) if len(known) >= rule["min_years"] else None


def leverage_and_cover(values: Values, table: Mapping[str, Any]) -> dict[str, float | None]:
    names = ("debt_to_equity", "debt_to_ebitda", "interest_cover")
    return {k: ratio(with_ebitda(values), table["health"][k], table["scale"]) for k in names}


def cash_conversion(values: Values, table: Mapping[str, Any]) -> float | None:
    return ratio(with_ebitda(values), table["health"]["cash_conversion"], table["scale"])


def measures(years: Mapping[str, Values], table: Mapping[str, Any]) -> dict[str, float | None]:
    """All measures of one firm, taken from its last year."""
    last = years[max(years)] if years else {}
    return {
        "margin_volatility": margin_volatility(years, table),
        **leverage_and_cover(last, table),
        "cash_conversion": cash_conversion(last, table),
    }


def firm_years(panel: Panel) -> dict[str, dict[str, Values]]:
    out: dict[str, dict[str, Values]] = defaultdict(dict)
    for firm, year, row in zip(panel.firms, panel.years, peer_rows(panel), strict=True):
        out[firm][year] = {k: v for k, v in row.items() if not (isinstance(v, float) and pd.isna(v))}
    return dict(out)


def missing_fields(years: Mapping[str, Values], table: Mapping[str, Any]) -> dict[str, list[str]]:
    """The figures that each measure still needs from the company's last year."""
    last = with_ebitda(years[max(years)]) if years else {}
    out = {}
    for name, spec in table["health"].items():
        out[name] = [k for k in (*spec["over"], *spec["under"]) if last.get(k) is None]
    return out


def reason(fields: list[str], labels: Mapping[str, str]) -> str:
    """Names what is missing, so the reader can fill it in."""
    if not fields:
        return "its figures cannot be divided"
    names = [labels[f] + (" (or depreciation)" if f == "ebitda" else "") for f in fields]
    return f"{' and '.join(names)} {'is' if len(names) == 1 else 'are'} missing"


class FinancialHealthEngine(BaseAgent):
    manifest = manifest("M17.4", "Financial Health Engine", "engine", PANEL_READS, "AnalysisResult")
    sub_agents = {
        "Margin volatility": margin_volatility,
        "Leverage and cover": leverage_and_cover,
        "Cash conversion": cash_conversion,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        panel, table = load_panel(ctx), ctx.config.load("ratios")
        if panel is None:
            return Result.missing("panel snapshot")
        company = measures(history(ctx.profile(), panel.snapshot.unit), table)
        peers = {firm: measures(years, table) for firm, years in firm_years(panel).items()}
        frame = pd.DataFrame.from_dict(peers, orient="index", columns=list(company), dtype=float)
        medians = {k: None if pd.isna(v) else float(v) for k, v in frame.median().items()}
        skipped = sorted(k for k, v in company.items() if v is None)
        if len(skipped) == len(company) and all(v is None for v in medians.values()):
            return Result.missing("balance sheet and cash flow figures")
        labels = {k: table["health"][k]["label"] for k in table["health"]} | {"margin_volatility": "Margin volatility"}
        values = {
            "company": company,
            "peers": peers,
            "peer_median": medians,
            "peer_count": {k: int(v) for k, v in frame.notna().sum().items()},
            "labels": labels,
            "skipped": skipped,
        }
        absent = missing_fields(history(ctx.profile(), panel.snapshot.unit), table)
        groups = ctx.config.load("intake")["groups"].values()
        names = {k: f["label"] for g in groups for k, f in g["fields"].items()}
        if skipped:
            values["missing"] = {str(i): absent.get(k, []) for i, k in enumerate(skipped)}
        notes = {k: reason(v, names) for k, v in absent.items()}
        notes["margin_volatility"] = "it needs the net sales and operating profit of at least three years"
        warnings = [f"{labels[k]} is left out: {notes[k]}." for k in skipped]
        return Result.of(
            [
                AnalysisResult(
                    module="M17",
                    agent_id="M17.4",
                    topic="financial_health",
                    snapshot_id=panel.snapshot.snapshot_id,
                    seed=ctx.seed,
                    values=values,
                    warnings=warnings,
                    references=[panel.snapshot.id],
                )
            ]
        )
