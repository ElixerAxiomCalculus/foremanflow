"""Synthetic bearing industry. Every name and figure here is invented."""

from __future__ import annotations

import csv
import io
from decimal import Decimal

import numpy as np

YEARS = ("FY2024", "FY2025")
ALPHA = np.array([0.55, 0.15, 0.15, 0.05])


def industry(firms: int = 20, seed: int = 11, years: tuple[str, ...] = YEARS) -> list[dict[str, object]]:
    """Two linked years per firm; the accounts add up exactly."""
    rng = np.random.default_rng(seed)
    out: list[dict[str, object]] = []
    size = rng.lognormal(4.0, 0.7, firms)
    mix = rng.lognormal(0, 0.2, (firms, 4))
    u = np.abs(rng.normal(0, 0.28, firms))
    for i in range(firms):
        for t, year in enumerate(years):
            x = size[i] * np.array([0.55, 0.15, 0.25, 0.05]) * mix[i] * 1.07**t * rng.lognormal(0, 0.03, 4)
            sales = 5.8 * np.prod(x**ALPHA) * np.exp(rng.normal(0, 0.05) - u[i] * (1 - 0.1 * t))
            out.append({"firm": f"Synthetic Firm {i + 1:02d}", "fiscal_year": year, **accounts(x, sales, rng)})
    return out


def accounts(x: np.ndarray, sales: float, rng: np.random.Generator) -> dict[str, Decimal]:
    def d(v: float) -> Decimal:
        return Decimal(str(round(float(v), 2)))

    a = {
        "net_sales": d(sales),
        "materials_cost": d(x[0]),
        "employee_cost": d(x[1]),
        "net_fixed_assets": d(x[2]),
        "power_fuel": d(x[3]),
        "stores_spares": d(0.02 * sales),
        "freight": d(0.015 * sales),
        "repairs": d(0.01 * sales),
        "other_income": d(0.01 * sales),
        "traded_goods": d(0.02 * sales),
        "inventory_change": d(rng.normal(0, 0.01) * sales),
        "finance_cost": d(0.12 * x[2] * 0.6),
        "depreciation": d(0.09 * x[2]),
    }
    a["other_expenses"] = a["power_fuel"] + a["stores_spares"] + a["freight"] + a["repairs"] + d(0.03 * sales)
    a["provident_fund"], a["staff_welfare"] = d(0.08 * x[1]), d(0.05 * x[1])
    a["salaries_wages"] = a["employee_cost"] - a["provident_fund"] - a["staff_welfare"]
    a["total_income"] = a["net_sales"] + a["other_income"]
    a["total_expenses"] = sum(
        (
            a[k]
            for k in (
                "materials_cost",
                "traded_goods",
                "inventory_change",
                "employee_cost",
                "finance_cost",
                "depreciation",
                "other_expenses",
            )
        ),
        Decimal(0),
    )
    a["profit_before_tax"] = a["total_income"] - a["total_expenses"]
    a["tax"] = d(max(0.0, float(a["profit_before_tax"])) * 0.25)
    a["net_profit"] = a["profit_before_tax"] - a["tax"]
    a["operating_profit"] = a["profit_before_tax"] + a["finance_cost"] - a["other_income"]
    a["inventories"], a["receivables"], a["payables"] = d(0.16 * sales), d(0.19 * sales), d(0.14 * sales)
    a["cash"], a["borrowings"], a["equity"] = d(0.05 * sales), d(0.6 * x[2]), d(0.9 * x[2] + 0.2 * sales)
    a["total_assets"] = a["net_fixed_assets"] + a["inventories"] + a["receivables"] + a["cash"]
    a["operating_cash_flow"] = a["net_profit"] + a["depreciation"] - d(0.01 * sales)
    a["capital_expenditure"] = d(0.12 * x[2])
    return a


def panel_csv(rows: list[dict[str, object]] | None = None) -> bytes:
    """The hand-built panel template filled with synthetic rows."""
    text = io.StringIO()
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(["firm", "fiscal_year", "variable", "value", "unit", "basis", "source_file", "page", "note"])
    for row in rows or industry():
        for page, (name, value) in enumerate(list(row.items())[2:], start=80):
            writer.writerow(
                [
                    row["firm"],
                    row["fiscal_year"],
                    name,
                    value,
                    "INR crore",
                    "standalone",
                    "synthetic-report.pdf",
                    page,
                    "synthetic",
                ]
            )
    return text.getvalue().encode()


def company_body(**changes: object) -> dict[str, object]:
    """A synthetic company with clearly heavier costs than its peers."""
    row = industry(1, seed=5)[1]
    figures = []
    for name, value in list(row.items())[2:]:
        if name in ("salaries_wages", "provident_fund", "staff_welfare"):
            continue
        figures.append(
            {
                "field_id": name,
                "value": str(value),
                "unit": "INR crore",
                "currency": "INR",
                "period": "FY2025",
            }
        )
    body: dict[str, object] = {
        "name": "Testbed Synthetic Bearings Pvt Ltd",
        "products": ["ball bearings"],
        "processes": ["grinding", "super-finishing", "heat treatment"],
        "markets": ["automotive"],
        "sites": ["Synthetic City"],
        "attributes": {
            "steel_share": 62.0,
            "top_customer_share": 24.0,
            "top_supplier_share": 35.0,
            "export_share": 12.0,
            "installed_capacity": 24000000.0,
            "utilisation": 71.0,
        },
        "figures": figures,
        "synthetic": True,
    }
    return body | changes


def plan_body() -> dict[str, object]:
    """A synthetic start-up that has only a plan."""
    base = {"materials_cost": 22.0, "employee_cost": 6.5, "net_fixed_assets": 14.0, "power_fuel": 2.1}
    figures = [
        {
            "field_id": k,
            "value": str(round(v * scale, 2)),
            "unit": "INR crore",
            "currency": "INR",
            "period": "FY2027",
            "status": "plan",
            "scenario": scenario,
            "basis_note": "estimate",
        }
        for scenario, scale, sales in (("low", 0.9, 38.0), ("expected", 1.0, 52.0), ("high", 1.05, 66.0))
        for k, v in {**base, "net_sales": sales / scale}.items()
    ]
    return company_body(name="Planned Synthetic Bearing Startup", stage="plan_only", figures=figures, attributes={})
