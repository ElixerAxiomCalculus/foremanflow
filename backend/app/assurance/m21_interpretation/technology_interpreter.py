from __future__ import annotations

from app.assurance.claim_maker import ClaimMaker, redo_reasons
from app.contracts import AnalysisResult, ControlNote, Peer, Result, Task, TechObservation
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def capability_claims(
    make: ClaimMaker, gaps: AnalysisResult, peers: dict[str, Peer], share: float, most: int = 4
) -> None:
    """Capabilities on which a quoted leader level stands above the company's."""
    behind = [(i, g) for i, g in enumerate(gaps.values["gaps"]) if g["state"] == "behind" and g["firm"] in peers]
    for i, gap in behind[:most]:
        slots = {
            "capability": (gaps, f"names/{gap['capability']}"),
            "firm": (peers[gap["firm"]], "name"),
            "leader": (gaps, f"gaps/{i}/leader"),
            "own": (gaps, f"gaps/{i}/company"),
        }
        make.add("capability_behind", slots, [gaps], "medium", share * gap.get("weighted", 0.0))


def evidence_citations(
    make: ClaimMaker,
    maturity: AnalysisResult,
    gaps: AnalysisResult,
    rows: dict[str, TechObservation],
    peers: dict[str, Peer],
    most: int = 4,
) -> None:
    """One claim for each quote behind a leader's level."""
    cited = [(e, rows[e["record"]]) for e in gaps.values["evidence"] if e["record"] in rows and e["firm"] in peers]
    for item, row in cited[:most]:
        if not row.quote:
            continue
        slots = {"capability": (maturity, f"names/{item['capability']}"), "firm": (peers[item["firm"]], "name")}
        name = "capability_evidence_undated"
        if row.dated:
            name, slots = "capability_evidence", slots | {"date": (row, "dated")}
        make.add(name, slots, [row], "medium", 0.01, [row.quote])


def unknowns(make: ClaimMaker, gaps: AnalysisResult, peers: dict[str, Peer], most: int = 3) -> None:
    """A missing level is stated as unknown, never as zero."""
    open_points = [(i, g) for i, g in enumerate(gaps.values["gaps"]) if g["state"] != "behind" and g["firm"] in peers]
    for i, gap in open_points[:most]:
        slots = {
            "capability": (gaps, f"names/{gap['capability']}"),
            "firm": (peers[gap["firm"]], "name"),
            "leader": (gaps, f"gaps/{i}/leader"),
        }
        make.add("capability_unknown", slots, [gaps], "high", 0.01)


class TechnologyInterpreter(BaseAgent):
    manifest = manifest(
        "M21.2", "Technology Interpreter", "worker", "AnalysisResult TechObservation Peer ControlNote", "Claim"
    )
    sub_agents = {
        "Capability claims": capability_claims,
        "Evidence citations": evidence_citations,
        "Unknowns": unknowns,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        found = {r.topic: r for r in ctx.read(AnalysisResult)}
        maturity, gaps = found.get("maturity"), found.get("capability_gaps")
        if maturity is None:
            return Result.missing("technology results")
        peers = {p.firm_id: p for p in ctx.read(Peer) if p.decision == "include"}
        unit = ctx.config.get("variables", "canonical_unit")
        make = ClaimMaker(
            ctx.config.load("templates/claims"), 200, unit, task.loop, redo_reasons(ctx.read(ControlNote), task.loop)
        )
        if maturity.values["firms"]["company"]["coverage"] > 0:
            slots = {k: (maturity, f"firms/company/{k}") for k in ("low", "high", "coverage")}
            make.add("maturity", slots, [maturity], "medium", 0.05)
        if gaps:
            capability_claims(make, gaps, peers, ctx.config.get("report", "technology_stake"))
            evidence_citations(make, maturity, gaps, {o.id: o for o in ctx.read(TechObservation)}, peers)
            unknowns(make, gaps, peers)
        for i, _ in enumerate(maturity.warnings):
            make.add("note", {"note": (maturity, f"warnings/{i}")}, [maturity], "high", 0.02)
        return Result.of([*make.claims])
