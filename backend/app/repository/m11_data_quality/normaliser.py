from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from app.analysis.panel import from_profile
from app.analysis.series import Series, read_series
from app.contracts import (
    CompanyProfile,
    ControlNote,
    Observation,
    Problem,
    RawDocument,
    Record,
    Result,
    Task,
)
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.nlp.lineage import printed
from app.nlp.periods import aligned_year, year_number
from app.nlp.quantities import convert_money, split_unit

SIX = Decimal("0.000001")


def currency_rate(series: Series | None, currency: str, base: str, year: str, month: int = 3) -> float | None:
    """Average rate of the fiscal year; only US dollars have a published series here."""
    if currency == base:
        return 1.0
    return series.fiscal(year, month) if series and (currency, base) == ("USD", "INR") else None


def price_factor(series: Series | None, year: str, base_year: str | None, month: int = 3) -> float | None:
    """Prices of the base year divided by prices of this year."""
    if series is None or base_year is None:
        return None
    now, then = series.fiscal(base_year, month), series.fiscal(year, month)
    return now / then if now and then else None


def fiscal_year(row: Observation, month: int = 3) -> str:
    """Base fiscal year of a value, moved only when the firm closes in another month."""
    end = next((f[5:] for f in row.flags if f.startswith("ends:")), None)
    return aligned_year(date.fromisoformat(end), month) if end else row.fiscal_year


def base_year_of(series: Series | None) -> str | None:
    """Latest fiscal year fully covered by the price index."""
    return f"FY{max(series.values)}" if series else None


class Normaliser(BaseAgent):
    manifest = manifest(
        "M11.1",
        "Normaliser",
        "worker",
        "Observation RawDocument CompanyProfile",
        "Observation CompanyFigures ControlNote",
    )
    sub_agents = {"Currency": currency_rate, "Inflation": price_factor, "Fiscal-year alignment": fiscal_year}

    async def run(self, task: Task, ctx: Context) -> Result:
        table, rules = ctx.config.load("variables"), ctx.config.load("analysis")
        unit, money, month = table["canonical_unit"], table["base_currency"], rules["quality"]["base_month"]
        files = ctx.read(RawDocument)
        rates = read_series(ctx.settings, files, rules["series"]["exchange_rate"])
        prices = read_series(ctx.settings, files, rules["series"]["price_index"])
        base_year = base_year_of(prices)
        price_base = f"{base_year} prices" if base_year else "nominal"
        by_id = {o.id: o for o in ctx.read(Observation, history=True)}
        out: list[Record] = []
        no_rate: set[str] = set()
        used: dict[str, float] = {}
        for row in ctx.read(Observation):
            if row.stage == "raw" or (row.stage in ("normalised", "resolved") and row.price_base == price_base):
                continue
            source = printed(row, by_id)
            currency = split_unit(source.unit)[0]
            year = fiscal_year(source, month)
            rate = currency_rate(rates, currency, money, year, month)
            if rate is None:
                no_rate.add(currency)
                continue
            factor = price_factor(prices, year, base_year, month) or 1.0
            scaled = convert_money(source.value, source.unit, unit.replace(money, currency))
            value = scaled if rate * factor == 1 else (scaled * Decimal(repr(rate * factor))).quantize(SIX)
            if rate != 1:
                used[f"{currency} {year}"] = round(rate, 4)
            out.append(
                row.revise(
                    stage="normalised", value=value, unit=unit, currency=money, fiscal_year=year, price_base=price_base
                )
            )
        profile = ctx.profile()
        if profile:
            out += company_figures(profile, unit, money, rates, prices, base_year, month)
        if not by_id and not profile:
            return Result.missing("observations")
        stored = {
            s.code: {"document_id": s.document_id, "last_updated": s.published}
            for s in (rates, prices)
            if s is not None
        }
        values: dict[str, Any] = {"price_base": price_base, "unit": unit, "series": stored, "rates": used}
        out.append(ControlNote(agent_id="M11.1", topic="normalisation", values=values))
        problems = [
            Problem(code="no_rate", message=f"No dated exchange rate for {c}", subject=c) for c in sorted(no_rate)
        ]
        if prices is None:
            problems.append(Problem(code="no_price_index", message="Values stay in nominal prices"))
        return Result.of(out, problems)


def company_figures(
    profile: CompanyProfile,
    unit: str,
    money: str,
    rates: Series | None,
    prices: Series | None,
    base: str | None,
    month: int,
) -> list[Record]:
    """The company's own figures on the same unit and price base."""
    out: list[Record] = []
    currencies = {split_unit(f.unit)[0] for f in profile.figures if money_like(f.unit)}
    for currency in sorted(currencies):
        for row in from_profile(profile, unit.replace(money, currency)):
            rate = currency_rate(rates, currency, money, row.period, month)
            if rate is None:
                continue
            factor = price_factor(prices, row.period, base, month)
            late = base is not None and year_number(row.period) > year_number(base)
            note = "nominal prices" if factor is None or late else f"{base} prices"
            total = rate * (1.0 if factor is None or late else factor)
            values = {k: v * total for k, v in row.values.items()}
            out.append(row.revise(values=values, unit=unit, factor=total, note=note, supersedes=None))
    return out


def money_like(unit: str) -> bool:
    try:
        split_unit(unit)
    except ValueError:
        return False
    return True
