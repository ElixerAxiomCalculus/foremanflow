from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from app.analysis.engine.schema import Observation as EngineObservation
from app.analysis.engine.schema import ProvenanceRecord, build_panel
from app.contracts import CoverageReport, Observation, PanelSnapshot, Peer, Result, Task, VariableSet
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.hashing import stable_hash

STAGES = {"verified": 0, "normalised": 1, "resolved": 2}


def pick_rows(rows: list[Observation], firms: set[str] | None, variables: list[str]) -> list[Observation]:
    """Furthest checked version of each firm, year and variable; tiers 1 and 2 only."""
    best: dict[tuple[str, str, str], Observation] = {}
    for row in rows:
        if row.stage not in STAGES or row.variable not in variables or row.provenance.tier > 2:
            continue
        if firms is not None and row.firm_id not in firms:
            continue
        key = (row.firm_id, row.fiscal_year, row.variable)
        old = best.get(key)
        if old is None or STAGES[row.stage] >= STAGES[old.stage]:
            best[key] = row
    return [best[k] for k in sorted(best)]


def freeze(rows: list[Observation], inputs: list[str], outputs: list[str]) -> tuple[pd.DataFrame, dict[str, str]]:
    """Complete panel rows and the reason for every dropped one."""
    typed = [
        EngineObservation(
            firm_id=r.firm_id,
            fiscal_year=r.fiscal_year,
            variable=r.variable,
            value=float(r.value),
            unit=r.unit,
            provenance=ProvenanceRecord(
                source_tier=int(r.provenance.tier),
                source_ref=r.provenance.source_ref,
                locator=r.provenance.locator,
                extraction_method="manual",
                extracted_at=r.provenance.extracted_at,
                confidence=r.provenance.confidence,
            ),
        )
        for r in rows
    ]
    panel, dropped = build_panel(typed, inputs, outputs)
    reasons = {
        f"{i[0]} {i[1]}": "missing " + ", ".join(r["missing"])
        for i, r in zip(dropped.index, dropped.to_dict("records"), strict=True)
    }
    return panel.sort_index(), reasons


def snapshot_id(panel: pd.DataFrame, inputs: list[str], outputs: list[str]) -> str:
    """Name that depends only on the figures and the variables."""
    rows = [[*map(str, i), *(repr(float(v)) for v in r)] for i, r in zip(panel.index, panel.to_numpy(), strict=True)]
    return "snap-" + stable_hash([inputs, outputs, rows])[:16]


def lineage(rows: list[Observation]) -> dict[str, list[str]]:
    """Observation ids behind each panel row."""
    out: dict[str, list[str]] = {}
    for row in rows:
        out.setdefault(f"{row.firm_id} {row.fiscal_year}", []).append(row.id)
    return out


def save_panel(folder: Path, name: str, panel: pd.DataFrame) -> str:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}.parquet"
    if not path.exists():
        panel.reset_index().to_parquet(path, index=False)
    return path.name


class SnapshotManager(BaseAgent):
    manifest = manifest(
        "M09.5", "Snapshot Manager", "worker", "Observation VariableSet Peer CoverageReport", "PanelSnapshot"
    )
    sub_agents = {"Panel freeze": freeze, "Snapshot ID": snapshot_id, "Lineage view": lineage}

    async def run(self, task: Task, ctx: Context) -> Result:
        variables = ctx.latest(VariableSet)
        inputs = variables.inputs if variables else ctx.config.get("variables", "default_inputs")
        outputs = variables.outputs if variables else ctx.config.get("variables", "default_outputs")
        peers = ctx.read(Peer)
        firms = {p.firm_id for p in peers if p.decision == "include"} if peers else None
        extra = [v for v in ctx.config.load("variables")["variables"] if v not in inputs + outputs]
        shared = [o for o in ctx.read(Observation) if o.company_id is None]
        rows = pick_rows(shared, firms, inputs + outputs)
        if not rows:
            return Result.missing("checked peer figures")
        units = {r.unit for r in rows}
        if len(units) > 1:
            return Result.missing(f"common unit, found {sorted(units)}")
        panel, dropped = freeze(rows, inputs, outputs)
        if panel.empty:
            return Result.missing("complete firm-year")
        name = snapshot_id(panel, inputs, outputs)
        others = pick_rows(shared, firms, extra)
        side: dict[tuple[str, str], dict[str, float]] = {}
        for row in others:
            if row.unit in units:
                side.setdefault((row.firm_id, row.fiscal_year), {})[row.variable] = float(row.value)
        records: list[dict[str, Any]] = [
            {
                "firm_id": i[0],
                "fiscal_year": i[1],
                **{str(k): float(v) for k, v in row.items()},
                "other": side.get(i, {}),
            }
            for i, row in zip(panel.index, panel.to_dict("records"), strict=True)
        ]
        report = ctx.latest(CoverageReport)
        share = len(panel) / (len(panel) + len(dropped))
        snapshot = PanelSnapshot(
            snapshot_id=name,
            inputs=inputs,
            outputs=outputs,
            rows=records,
            dropped=dropped,
            lineage=lineage(rows),
            unit=units.pop(),
            file=save_panel(ctx.settings.data_path / "snapshots", name, panel),
            coverage=report.share_covered if report and report.share_covered is not None else share,
        )
        return Result.of([snapshot])
