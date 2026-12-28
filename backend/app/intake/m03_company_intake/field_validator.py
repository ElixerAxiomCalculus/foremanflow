from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Any

import numpy as np

from app.contracts import CompanyProfile, ControlNote, Problem, QualityFlag, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.intake.m03_company_intake.form import fields
from app.nlp.quantities import convert_money, split_unit

Finding = dict[str, Any]


def check_units(profile: CompanyProfile, form: dict[str, Any]) -> list[Finding]:
    """One currency, known units and no impossible signs."""
    out: list[Finding] = []
    specs, currencies = fields(form), set()
    for figure in profile.figures:
        spec = specs.get(figure.field_id)
        if spec is None:
            out.append({"field": figure.field_id, "problem": "unknown field", "hard": True})
            continue
        if spec["kind"] == "money":
            try:
                currency, _ = split_unit(figure.unit)
                currencies.add(currency)
            except ValueError as error:
                out.append({"field": figure.field_id, "problem": str(error), "hard": True})
        if spec["kind"] == "percent" and (figure.unit != "%" or not 0 <= figure.value <= 100):
            out.append({"field": figure.field_id, "problem": "must be a percent from 0 to 100", "hard": True})
        if not spec.get("signed") and figure.value < 0:
            out.append({"field": figure.field_id, "problem": "cannot be negative", "hard": True})
    if len(currencies) > 1:
        out.append({"field": "currency", "problem": f"mixed currencies {sorted(currencies)}", "hard": True})
    return out


def by_period(profile: CompanyProfile, unit: str) -> dict[tuple[str, str | None], dict[str, Decimal]]:
    """Money figures in one unit, grouped by period and scenario."""
    out: dict[tuple[str, str | None], dict[str, Decimal]] = defaultdict(dict)
    for figure in profile.figures:
        try:
            currency = split_unit(figure.unit)[0]
        except ValueError:
            continue
        target = f"{currency} {unit.partition(' ')[2]}".strip()
        value = convert_money(figure.value, figure.unit, target)
        out[(figure.period, figure.scenario)][figure.field_id] = value
    return out


def check_identities(values: dict[str, Decimal], table: dict[str, Any], rounding: Decimal) -> list[Finding]:
    """Test each accounting identity whose main terms are all present."""
    out: list[Finding] = []
    optional = set(table["optional_terms"])
    for name, terms in table["identities"].items():
        if any(t not in values and t not in optional for t in terms):
            continue
        gap = sum((values.get(t, Decimal(0)) * sign for t, sign in terms.items()), Decimal(0))
        if abs(gap) > rounding * len(terms):
            out.append({"field": name, "problem": f"does not add up, difference {gap}", "hard": False})
    return out


def check_ranges(values: dict[str, Decimal], ranges: dict[str, list[float]]) -> list[Finding]:
    sales = values.get("net_sales")
    if not sales:
        return []
    out: list[Finding] = []
    for name, (low, high) in ranges.items():
        if name in values and not low <= (share := float(values[name] / sales)) <= high:
            out.append({"field": name, "problem": f"is {share:.1%} of sales, please check", "hard": False})
    return out


def check_jumps(series: dict[str, list[float]]) -> list[Finding]:
    """Robust test for a value far from the company's own other years."""
    out: list[Finding] = []
    for name, points in series.items():
        logs = np.log([p for p in points if p > 0])
        if len(logs) < 4:
            continue
        middle = np.median(logs)
        spread = max(1.4826 * np.median(np.abs(logs - middle)), 0.1)
        if np.max(np.abs(logs - middle)) / spread > 5:
            out.append({"field": name, "problem": "one year is far from the others", "hard": False})
    return out


def validate(profile: CompanyProfile, form: dict[str, Any], table: dict[str, Any]) -> list[Finding]:
    """All checks on one profile."""
    out = check_units(profile, form)
    series: dict[str, list[float]] = defaultdict(list)
    for (period, scenario), values in by_period(profile, table["canonical_unit"]).items():
        found = check_identities(values, table, Decimal(str(form["rounding"])))
        found += check_ranges(values, form["ranges"])
        out += [f | {"period": period} for f in found]
        if scenario in (None, "expected"):
            for name, value in values.items():
                series[name].append(float(value))
    return out + check_jumps(series)


class FieldValidator(BaseAgent):
    manifest = manifest("M03.3", "Field Validator", "worker", "CompanyProfile", "ControlNote QualityFlag")
    sub_agents = {
        "Unit and currency lock": check_units,
        "Accounting identity check": check_identities,
        "Range check": check_ranges,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        profile = ctx.latest(CompanyProfile)
        if profile is None:
            return Result.missing("company profile")
        found = validate(profile, ctx.config.load("intake"), ctx.config.load("variables"))
        out: list[Record] = [ControlNote(agent_id="M03.3", topic="validation", values={"findings": found})]
        for item in found:
            out.append(
                QualityFlag(
                    firm_id=str(ctx.company_id),
                    fiscal_year=item.get("period"),
                    variable=item["field"],
                    check="intake",
                    severity="warn",
                    message=f"{item['field']} {item['problem']}",
                )
            )
        problems = [Problem(code="invalid_figure", message=f"{f['field']}: {f['problem']}") for f in found if f["hard"]]
        return Result.of(out, problems)
