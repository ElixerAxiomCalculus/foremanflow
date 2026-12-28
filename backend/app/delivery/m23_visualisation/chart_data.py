from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.contracts import AnalysisResult, PanelSnapshot

Rows = list[dict[str, Any]]


def frontier_rows(
    result: AnalysisResult, snapshot: PanelSnapshot, group: AnalysisResult | None, names: Mapping[str, str]
) -> Rows:
    """Every firm-year, the company and its peer-mix target on two totals."""
    leading = set(group.values["leading"]) if group else set()
    rows = []
    for r in snapshot.rows:
        key = f"{r['firm_id']} {r['fiscal_year']}"
        rows.append(
            {
                "name": f"{names.get(r['firm_id'], r['firm_id'])}, {r['fiscal_year']}",
                "inputs": sum(r[v] for v in snapshot.inputs),
                "sales": r[snapshot.outputs[0]],
                "group": "Leading peers" if key in leading else "Other peers",
            }
        )
    main = result.values["main"]
    row = result.values["company"].get(main) if main else None
    if row and row.get("status") == "optimal":
        target = sum(row["input_targets"].values())
        rows.append(
            {
                "name": "Company",
                "inputs": target - sum(row["input_gaps"].values()),
                "sales": row["output_targets"][snapshot.outputs[0]],
                "group": "Company",
            }
        )
    return rows


def bridge_rows(result: AnalysisResult) -> Rows:
    """Steps from the peer mix to the company; the last bar equals the sum."""
    v = result.values
    level, rows = (
        v["peer_total"],
        [{"label": "Peer mix", "start": 0.0, "end": v["peer_total"], "side": "Total", "gap": v["peer_total"]}],
    )
    for line in v["lines"]:
        rows.append(
            {
                "label": line["label"],
                "start": level,
                "end": level + line["gap"],
                "gap": line["gap"],
                "side": "Above peers" if line["gap"] > 0 else "Below peers",
            }
        )
        level += line["gap"]
    return [
        *rows,
        {"label": "Company", "start": 0.0, "end": v["company_total"], "side": "Total", "gap": v["company_total"]},
    ]


def value_rows(result: AnalysisResult) -> Rows:
    return [
        {
            "label": g["label"],
            "value": g["value"],
            "raw": g["raw"],
            "low": g["interval"][0] if g["interval"] else None,
            "high": g["interval"][1] if g["interval"] else None,
            "kind": "One-time capital" if g["kind"] == "capital" else "Yearly cost",
        }
        for g in result.values["gaps"]
    ]


def heatmap_rows(result: AnalysisResult, names: Mapping[str, str], most: int = 8) -> Rows:
    """Known levels; a missing level is a gap marked with a question sign."""
    firms = result.values["firms"]
    shown = sorted(
        (f for f in firms if f != "company" and firms[f]["coverage"] > 0), key=lambda f: (-firms[f]["coverage"], f)
    )[:most]
    return [
        {
            "firm": "Company" if f == "company" else names.get(f, f),
            "capability": result.values["names"][k],
            "level": level,
            "text": "?" if level is None else str(level),
        }
        for f in ["company", *shown]
        for k, level in firms[f]["levels"].items()
    ]


def sweep_rows(result: AnalysisResult) -> Rows:
    main = result.values["main"]
    row = result.values["scenarios"].get(main) if main else None
    return [{"sales": s, "score": t} for s, t in row["sweep"] if t is not None] if row else []


def map_rows(result: AnalysisResult, names: Mapping[str, str]) -> Rows:
    return [
        {**r, "name": "Company" if r["firm"] == "company" else names.get(r["firm"], r["firm"])}
        for r in result.values["points"]
    ]
