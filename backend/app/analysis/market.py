"""Market totals that can carry a share figure, and the company's sales beside them."""

from __future__ import annotations

from typing import Any

from app.analysis.series import Series
from app.contracts import CompanyProfile, Fact
from app.nlp.periods import year_number
from app.nlp.quantities import split_unit


def index_series(facts: list[Fact], code: str) -> Series | None:
    """Yearly values of a stored price or exchange-rate series."""
    found = [f for f in facts if f.topic == "price_index" and f.values.get("code") == code]
    if not found:
        return None
    values = {int(y): float(v) for y, v in found[-1].values["values"].items()}
    return Series(code, found[-1].document_id or "", "", values)


def market_totals(
    facts: list[Fact], rule: dict[str, Any], unit: str, rates: Series | None
) -> dict[int, dict[str, Any]]:
    """Low and high total per year for the home market; a single weak estimate is not enough."""
    out: dict[int, dict[str, Any]] = {}
    for f in facts:
        v = f.values
        if f.topic != "market_size" or v["place"] != rule["home"] or v["scope"] == "not stated":
            continue
        if v["estimates"] < rule["weak_estimates"] and int(f.tier) > 2:
            continue
        rate = 1.0
        if split_unit(v["unit"])[0] != split_unit(unit)[0]:
            found = rates.values.get(int(v["year"])) if rates and split_unit(v["unit"])[0] == "USD" else None
            if found is None:
                continue
            rate = found
        scale = rate * float(split_unit(v["unit"])[1] / split_unit(unit)[1])
        row = {"low": v["low"] * scale, "high": v["high"] * scale, "record": f.id, "estimates": v["estimates"]}
        old = out.get(int(v["year"]))
        if old is None or row["estimates"] > old["estimates"]:
            out[int(v["year"])] = row
    return dict(sorted(out.items()))


def home_sales(profile: CompanyProfile, sales: dict[str, float]) -> tuple[dict[int, tuple[float, float]], bool]:
    """Sales in the home market by year; without an export share the range starts at zero exports only."""
    share = profile.attributes.get("export_share")
    known = isinstance(share, int | float) and not isinstance(share, bool)
    keep = 1 - float(share or 0) / 100 if known else 1.0
    return {year_number(p): (v * keep, v * keep) for p, v in sales.items()}, known
