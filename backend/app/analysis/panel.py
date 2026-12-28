from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from app.contracts import CompanyFigures, CompanyProfile, PanelSnapshot
from app.core.context import Context
from app.nlp.quantities import convert_money, split_unit


@dataclass
class Panel:
    """Peer matrix plus the company's own rows, ready for the engines."""

    snapshot: PanelSnapshot
    X: np.ndarray
    Y: np.ndarray
    names: list[str]
    firms: list[str]
    years: list[str]
    company: dict[str, CompanyFigures] = field(default_factory=dict)

    @property
    def inputs(self) -> list[str]:
        return self.snapshot.inputs

    @property
    def outputs(self) -> list[str]:
        return self.snapshot.outputs

    def point(self, scenario: str) -> tuple[np.ndarray, np.ndarray] | None:
        """Company inputs and outputs, or None when any is missing."""
        row = self.company.get(scenario)
        if row is None or any(v not in row.values for v in self.inputs + self.outputs):
            return None
        return np.array([row.values[v] for v in self.inputs]), np.array([row.values[v] for v in self.outputs])

    def main(self) -> tuple[str, CompanyFigures] | None:
        """Actual figures when they exist, otherwise the expected plan."""
        for scenario in ("actual", "expected"):
            if self.point(scenario) is not None:
                return scenario, self.company[scenario]
        return None

    def frame(self) -> pd.DataFrame:
        rows = [{**r.get("other", {}), **{k: v for k, v in r.items() if k != "other"}} for r in self.snapshot.rows]
        return pd.DataFrame(rows)


def from_profile(profile: CompanyProfile, unit: str) -> list[CompanyFigures]:
    """Latest actual year and the first plan year, converted by scale only."""
    out = []
    groups: dict[tuple[str, str], dict[str, float]] = {}
    for f in profile.figures:
        scenario = (f.scenario or "expected") if f.status == "plan" else "actual"
        try:
            split_unit(f.unit)
            value = float(convert_money(f.value, f.unit, unit))
        except ValueError:
            continue
        groups.setdefault((scenario, f.period), {})[f.field_id] = value
    for scenario in ("actual", "low", "expected", "high"):
        periods = sorted(p for s, p in groups if s == scenario)
        if periods:
            period = periods[-1] if scenario == "actual" else periods[0]
            out.append(CompanyFigures(period=period, scenario=scenario, values=groups[(scenario, period)], unit=unit))
    return out


def load_panel(ctx: Context) -> Panel | None:
    snapshot = ctx.latest(PanelSnapshot)
    if snapshot is None:
        return None
    X = np.array([[r[v] for v in snapshot.inputs] for r in snapshot.rows], float)
    Y = np.array([[r[v] for v in snapshot.outputs] for r in snapshot.rows], float)
    company: dict[str, CompanyFigures] = {c.scenario: c for c in ctx.read(CompanyFigures)}
    if not company and (profile := ctx.profile()):
        company = {c.scenario: c for c in from_profile(profile, snapshot.unit)}
    firms, years = [r["firm_id"] for r in snapshot.rows], [r["fiscal_year"] for r in snapshot.rows]
    names = [f"{f} {y}" for f, y in zip(firms, years, strict=True)]
    return Panel(snapshot, X, Y, names, firms, years, company)


PANEL_READS = "PanelSnapshot CompanyFigures CompanyProfile"
