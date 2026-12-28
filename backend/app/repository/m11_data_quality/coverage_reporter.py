from __future__ import annotations

from collections import Counter

from app.contracts import CoverageReport, FetchJob, Observation, Peer, Result, Task, VariableSet
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.nlp.periods import year_number

Cells = dict[str, dict[str, dict[str, float]]]


def missing_variables(cells: Cells, firms: list[str], wanted: list[str]) -> dict[str, int]:
    """Number of firms without a single year of each variable."""
    out: Counter[str] = Counter()
    for firm in firms:
        have = {v for year in cells.get(firm, {}).values() for v in year}
        out.update(v for v in wanted if v not in have)
    return dict(sorted(out.items()))


def dropped_firms(cells: Cells, firms: list[str], wanted: list[str], failed: dict[str, str]) -> dict[str, str]:
    """Reason for each firm without one complete year."""
    out = {}
    for firm in firms:
        years = cells.get(firm, {})
        if not years:
            out[firm] = failed.get(firm, "no figures found")
        elif not any(set(wanted) <= set(v) for v in years.values()):
            best = max(years.values(), key=lambda v: len(set(wanted) & set(v)))
            out[firm] = "missing " + ", ".join(v.replace("_", " ") for v in wanted if v not in best)
    return out


def sales_share(cells: Cells, firms: list[str], dropped: dict[str, str]) -> float | None:
    """Sales of usable firms as a share of all firms whose sales are known."""
    latest = {}
    for firm in firms:
        years = [y for y, v in cells.get(firm, {}).items() if v.get("net_sales", 0) > 0]
        if years:
            latest[firm] = cells[firm][max(years, key=year_number)]["net_sales"]
    total = sum(latest.values())
    return sum(v for f, v in latest.items() if f not in dropped) / total if total else None


class CoverageReporter(BaseAgent):
    manifest = manifest(
        "M11.5", "Coverage Reporter", "worker", "Observation Peer VariableSet FetchJob", "CoverageReport"
    )
    sub_agents = {
        "Dropped-firm log": dropped_firms,
        "Missing-variable log": missing_variables,
        "Industry share estimate": sales_share,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        chosen = ctx.latest(VariableSet)
        wanted = (
            chosen.inputs + chosen.outputs
            if chosen
            else (ctx.config.get("variables", "default_inputs") + ctx.config.get("variables", "default_outputs"))
        )
        cells: Cells = {}
        for o in ctx.read(Observation):
            if o.stage == "resolved" and int(o.provenance.tier) <= 2:
                cells.setdefault(o.firm_id, {}).setdefault(o.fiscal_year, {})[o.variable] = float(o.value)
        firms = sorted({p.firm_id for p in ctx.read(Peer) if p.decision == "include"} or cells)
        if not firms:
            return Result.missing("peer firms")
        failed = {
            j.firm_id: f"no source: {j.reason}"
            for j in ctx.read(FetchJob)
            if j.firm_id and j.topic == "finance" and j.status in ("failed", "denied", "not_configured")
        }
        dropped = dropped_firms(cells, firms, wanted, failed)
        share = sales_share(cells, firms, dropped)
        return Result.of(
            [
                CoverageReport(
                    firms_total=len(firms),
                    firms_complete=len(firms) - len(dropped),
                    dropped=dropped,
                    missing=missing_variables(cells, firms, wanted),
                    share_covered=share,
                    note="Share of the known sales of the listed firms, not of the whole industry",
                )
            ]
        )
