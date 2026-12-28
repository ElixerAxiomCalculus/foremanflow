from __future__ import annotations

from collections import defaultdict
from itertools import pairwise
from typing import Any

import numpy as np

from app.analysis.flags import changes
from app.analysis.reconcile import Checked, covariance, reconcile
from app.contracts import Observation, QualityFlag, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.nlp.lineage import printed
from app.nlp.periods import year_number
from app.nlp.quantities import split_unit

Group = dict[tuple[str, str], Observation]


def print_of(row: Observation) -> str:
    """One name for each printed copy of a year."""
    source = row.provenance.document_id or row.provenance.source_ref
    return f"{source} {'reprint' if row.comparative else 'first'}"


def rounding_of(row: Observation) -> float:
    """Size of the last printed digit."""
    exponent = row.value.as_tuple().exponent
    return float(split_unit(row.unit)[1]) * 10.0 ** (exponent if isinstance(exponent, int) else 0)


def check_profit(
    group: Group, identities: dict[str, dict[str, int]], optional: list[str], level: float
) -> tuple[Checked, list[tuple[str, str]], int] | None:
    """Reconcile every print of one firm-year against the accounting identities."""
    keys = sorted(group)
    place = {k: i for i, k in enumerate(keys)}
    scale = max(abs(float(o.value) * float(split_unit(o.unit)[1])) for o in group.values()) or 1.0
    x = np.array([float(group[k].value) * float(split_unit(group[k].unit)[1]) for k in keys]) / scale
    rounding = np.array([rounding_of(group[k]) for k in keys]) / scale
    rows = []
    for copy in sorted({c for c, _ in keys}):
        for terms in identities.values():
            missing = [v for v in terms if (copy, v) not in place]
            if any(v not in optional for v in missing):
                continue
            row = np.zeros(len(keys))
            for variable, sign in terms.items():
                if (copy, variable) in place:
                    row[place[(copy, variable)]] = sign
            rows.append(row)
    twins = []
    by_variable: dict[str, list[int]] = defaultdict(list)
    for key, i in place.items():
        by_variable[key[1]].append(i)
    for same in by_variable.values():
        for i, j in pairwise(same):
            twins.append((i, j))
            row = np.zeros(len(keys))
            row[i], row[j] = 1, -1
            rows.append(row)
    if not rows:
        return None
    return reconcile(np.array(rows), x, covariance(rounding, twins), level), keys, len(twins)


def check_segments(rows: list[Observation], limit: float) -> tuple[float, bool] | None:
    """Segment revenues against net sales."""
    parts = [float(o.value) for o in rows if o.variable.startswith("segment_revenue:")]
    sales = [float(o.value) for o in rows if o.variable == "net_sales"]
    if len(parts) < 2 or not sales or not sales[0]:
        return None
    gap = sum(parts) / sales[0] - 1
    return gap, abs(gap) > limit


def check_jump(series: dict[str, float], limit: float) -> list[tuple[str, float]]:
    """Years whose value changed by more than the allowed multiple."""
    years = sorted(series, key=year_number)
    out = []
    for a, b in pairwise(years):
        if series[a] > 0 and series[b] > 0:
            ratio = series[b] / series[a]
            if max(ratio, 1 / ratio) > limit:
                out.append((b, ratio))
    return out


class IdentityChecker(BaseAgent):
    manifest = manifest("M11.2", "Identity Checker", "worker", "Observation QualityFlag", "QualityFlag", timeout_s=600)
    sub_agents = {"Profit identity": check_profit, "Segment sums": check_segments, "Year-on-year jump": check_jump}

    async def run(self, task: Task, ctx: Context) -> Result:
        rows = [o for o in ctx.read(Observation) if o.stage in ("normalised", "resolved")]
        if not rows:
            return Result.missing("normalised observations")
        table, rules = ctx.config.load("variables"), ctx.config.load("analysis")["quality"]
        by_id = {o.id: o for o in ctx.read(Observation, history=True)}
        found: list[QualityFlag] = []
        years: dict[tuple[str, str], list[Observation]] = defaultdict(list)
        for row in rows:
            years[(row.firm_id, row.fiscal_year)].append(row)
        for (firm, year), members in sorted(years.items()):
            found += self._firm_year(firm, year, members, by_id, table, rules)
        series: dict[tuple[str, str], dict[str, float]] = defaultdict(dict)
        for row in rows:
            if not row.comparative:
                series[(row.firm_id, row.variable)][row.fiscal_year] = float(row.value)
        for (firm, variable), values in sorted(series.items()):
            if variable not in ("net_sales", "materials_cost", "employee_cost", "net_fixed_assets"):
                continue
            for year, ratio in check_jump(values, rules["jump_ratio"]):
                found.append(
                    self._flag(firm, year, variable, "jump", "warn", f"changed {ratio:.1f} times in one year", ratio)
                )
        return Result.of(changes(ctx.read(QualityFlag), found, ("identity", "segments", "jump")))

    def _flag(
        self,
        firm: str,
        year: str,
        variable: str | None,
        check: str,
        severity: Any,
        message: str,
        statistic: float | None = None,
        record: str | None = None,
    ) -> QualityFlag:
        name = (variable or "statement").replace("_", " ")
        return QualityFlag(
            firm_id=firm,
            fiscal_year=year,
            variable=variable,
            check=check,
            severity=severity,
            message=f"{name[:1].upper()}{name[1:]} {message}",
            statistic=statistic,
            observation_id=record,
        )

    def _firm_year(
        self, firm: str, year: str, members: list[Observation], by_id: dict[str, Observation], table: Any, rules: Any
    ) -> list[QualityFlag]:
        out = []
        identities = {**table["identities"], **table["notes_identities"]}
        for basis in sorted({o.basis for o in members}):
            same = [o for o in members if o.basis == basis]
            group = {(print_of(o), o.variable): printed(o, by_id) for o in same}
            current = {(print_of(o), o.variable): o for o in same}
            if len({split_unit(o.unit)[0] for o in group.values()}) > 1:
                continue
            result = check_profit(group, identities, table["optional_terms"], rules["reconcile_level"])
            if result and result[0].failed:
                checked, keys, twins = result
                if checked.suspect is not None and twins:
                    key = keys[checked.suspect]
                    message = "does not agree with the accounts of the same year"
                    out.append(
                        self._flag(
                            firm, year, key[1], "identity", "reject", message, float(checked.z.max()), current[key].id
                        )
                    )
                else:
                    message = "does not add up; the wrong line is not certain"
                    out.append(self._flag(firm, year, None, "identity", "reject", message, checked.statistic))
            segments = check_segments([o for o in same if not o.comparative], rules["segment_gap"])
            if segments and segments[1]:
                out.append(
                    self._flag(
                        firm, year, "net_sales", "segments", "warn", "differs from the sum of segments", segments[0]
                    )
                )
        return out
