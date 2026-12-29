from __future__ import annotations

from typing import Any

from app.contracts import AnalysisResult, IndustryScope, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.domain.industry import is_bearings


def certainty(value: float, interval: list[float] | tuple[float, float] | None) -> str:
    if interval is None or value <= 0:
        return "low"
    return "high" if interval[0] > 0 else "medium"


def cost_levers(gaps: list[dict[str, Any]], table: dict[str, Any], texts: str = "neutral") -> list[dict[str, Any]]:
    """One row for each line whose computed gap is above zero, with all its places to look."""
    out = []
    for gap in gaps:
        if gap["raw"] <= 1e-9:
            continue
        if places := table["cost"][texts].get(gap["line"], []):
            out.append(
                {
                    "id": gap["line"],
                    "label": gap["label"],
                    "text": "; ".join(places),
                    "type": "cost",
                    "gap": gap["line"],
                    "kind": gap["kind"],
                    "value": gap["value"],
                    "raw": gap["raw"],
                    "interval": gap["interval"],
                    "certainty": certainty(gap["value"], gap["interval"]),
                }
            )
    return out


def technology_levers(gaps: list[dict[str, Any]], table: dict[str, Any]) -> list[dict[str, Any]]:
    """Capability gaps; an unknown level is a question, not a gap."""
    return [
        {
            "id": g["capability"],
            "text": table["technology"].get(g["capability"], g["capability"]),
            "type": "technology",
            "gap": g["capability"],
            "levels": [g["company"], g["leader"]],
            "weight": g.get("weighted", 0.0),
            "certainty": "medium",
        }
        for g in gaps
        if g["state"] == "behind"
    ]


def scale_levers(row: dict[str, Any], table: dict[str, Any]) -> list[dict[str, Any]]:
    """Scale loss, with its direction read from the best-size peers."""
    scale, direction = row.get("scale"), row.get("size")
    if scale is None or direction is None or scale > 1 - table["scale"]["tolerance"]:
        return []
    return [
        {
            "id": direction,
            "text": table["scale"][direction],
            "type": "scale",
            "gap": "scale",
            "loss": 1 - scale,
            "certainty": "medium",
        }
    ]


class LeverMapper(BaseAgent):
    manifest = manifest("M20.2", "Lever Mapper", "worker", "AnalysisResult IndustryScope", "AnalysisResult")
    sub_agents = {"Cost levers": cost_levers, "Technology levers": technology_levers, "Scale levers": scale_levers}

    async def run(self, task: Task, ctx: Context) -> Result:
        found = {r.topic: r for r in ctx.read(AnalysisResult)}
        values, capability, envelopment = (found.get(t) for t in ("gap_values", "capability_gaps", "envelopment"))
        if values is None and capability is None:
            return Result.missing("computed gaps")
        table = ctx.config.load("rules/levers")
        order = {"high": 0, "medium": 1, "low": 2}
        texts = "bearings" if is_bearings(ctx.latest(IndustryScope)) else "neutral"
        cost = cost_levers(values.values["gaps"], table, texts) if values else []
        cost.sort(key=lambda r: (r["kind"] == "capital", order[r["certainty"]], -r["value"], r["id"]))
        technology = technology_levers(capability.values["gaps"], table) if capability else []
        technology.sort(key=lambda r: (-r["weight"], r["id"]))
        main = envelopment.values["main"] if envelopment else None
        row = envelopment.values["company"].get(main, {}) if envelopment and main else {}
        scale = scale_levers(row, table)
        levers = [{**r, "rank": i} for i, r in enumerate([*cost, *scale, *technology], start=1)]
        warnings = [] if capability is None else list(capability.warnings)
        return Result.of(
            [
                AnalysisResult(
                    module="M20",
                    agent_id="M20.2",
                    topic="levers",
                    seed=ctx.seed,
                    warnings=warnings,
                    snapshot_id=values.snapshot_id if values else None,
                    values={
                        "levers": levers,
                        "certainty": table["certainty"],
                        "unit": values.values["unit"] if values else None,
                    },
                    references=[r.id for r in (values, capability, envelopment) if r],
                )
            ]
        )
