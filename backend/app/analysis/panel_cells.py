from __future__ import annotations

from collections import defaultdict

from app.contracts import Observation
from app.nlp.quantities import convert_money, split_unit

ORDER = {"verified": 0, "normalised": 1, "resolved": 2}


def cells_of(rows: list[Observation], unit: str) -> dict[tuple[str, str], dict[str, float]]:
    """Furthest checked value of each firm-year and variable; other currencies are left out."""
    best: dict[tuple[str, str, str], Observation] = {}
    for o in rows:
        if o.stage not in ORDER or int(o.provenance.tier) > 2 or split_unit(o.unit)[0] != split_unit(unit)[0]:
            continue
        key = (o.firm_id, o.fiscal_year, o.variable)
        if key not in best or ORDER[o.stage] >= ORDER[best[key].stage]:
            best[key] = o
    out: dict[tuple[str, str], dict[str, float]] = defaultdict(dict)
    for (firm, year, variable), o in sorted(best.items()):
        out[(firm, year)][variable] = float(convert_money(o.value, o.unit, unit))
    return dict(out)


def latest_sales(cells: dict[tuple[str, str], dict[str, float]]) -> dict[str, float]:
    out = {}
    for (firm, _), values in sorted(cells.items()):
        if values.get("net_sales", 0) > 0:
            out[firm] = values["net_sales"]
    return out


def last_sales(rows: list[Observation], unit: str) -> dict[str, tuple[float, str]]:
    """Sales of each firm's last year, with that year."""
    out = {}
    for (firm, year), values in sorted(cells_of(rows, unit).items()):
        if values.get("net_sales", 0) > 0:
            out[firm] = (values["net_sales"], year)
    return out
