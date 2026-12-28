from __future__ import annotations

from typing import Any

from app.contracts import AnalysisResult, Peer, Result, Task, TechObservation
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def missing_capabilities(
    company: dict[str, int | None], leaders: dict[str, dict[str, int | None]]
) -> list[dict[str, Any]]:
    """Capabilities where a leader stands higher, or where the company is unknown."""
    out = []
    for key, own in company.items():
        known = {f: v[key] for f, v in leaders.items() if v.get(key) is not None}
        if not known:
            continue
        top = max(known, key=lambda f: (known[f] or 0, f))
        level = known[top] or 0
        if own is None:
            out.append(
                {"capability": key, "company": None, "leader": level, "firm": top, "state": "unknown for the company"}
            )
        elif level > own:
            out.append({"capability": key, "company": own, "leader": level, "firm": top, "state": "behind"})
    return sorted(out, key=lambda r: (r["state"] != "behind", -(r["leader"] - (r["company"] or 0)), r["capability"]))


def compare_ranges(company: dict[str, float], other: dict[str, float]) -> str:
    """A ranking is safe only when the two ranges do not overlap."""
    if company["high"] < other["low"]:
        return "behind"
    return "ahead" if company["low"] > other["high"] else "not separable"


def evidence_list(
    gaps: list[dict[str, Any]], firms: dict[str, Any], rows: dict[str, TechObservation]
) -> list[dict[str, Any]]:
    out = []
    for gap in gaps:
        found = rows.get(firms[gap["firm"]]["evidence"].get(gap["capability"], ""))
        if found:
            out.append(
                {
                    "capability": gap["capability"],
                    "firm": gap["firm"],
                    "quote": found.quote,
                    "source": found.source_ref,
                    "record": found.id,
                }
            )
    return out


class CapabilityGapEngine(BaseAgent):
    manifest = manifest(
        "M18.2", "Capability Gap Engine", "engine", "AnalysisResult TechObservation Peer", "AnalysisResult"
    )
    sub_agents = {
        "Missing capabilities": missing_capabilities,
        "Leader comparison": compare_ranges,
        "Evidence list": evidence_list,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        maturity = next((r for r in reversed(ctx.read(AnalysisResult)) if r.topic == "maturity"), None)
        if maturity is None:
            return Result.missing("maturity scores")
        firms, weights = maturity.values["firms"], maturity.values["weights"]
        leaders = [p.firm_id for p in ctx.read(Peer) if p.role == "leader" and p.firm_id in firms]
        # Without labelled leaders the comparison uses the best documented firms.
        rivals = leaders or [f for f in firms if f != "company" and firms[f]["coverage"] > 0]
        if not rivals:
            return Result.missing("firms to compare with")
        gaps = missing_capabilities(firms["company"]["levels"], {f: firms[f]["levels"] for f in rivals})
        for gap in gaps:
            if gap["company"] is not None:
                gap["weighted"] = round(weights[gap["capability"]] * (gap["leader"] - gap["company"]) / 4, 6)
        rows = {o.id: o for o in ctx.read(TechObservation)}
        evidence = evidence_list(gaps, firms, rows)
        values = {
            "gaps": gaps,
            "names": maturity.values["names"],
            "label": maturity.values["label"],
            "evidence": evidence,
            "against": {f: compare_ranges(firms["company"], firms[f]) for f in rivals},
            "leaders_known": bool(leaders),
            "company": {k: firms["company"][k] for k in ("low", "high", "coverage")},
        }
        return Result.of(
            [
                AnalysisResult(
                    module="M18",
                    agent_id="M18.2",
                    topic="capability_gaps",
                    seed=ctx.seed,
                    values=values,
                    warnings=maturity.warnings,
                    references=[maturity.id, *(e["record"] for e in evidence)],
                )
            ]
        )
