from __future__ import annotations

from typing import Any

from app.contracts import (
    ApprovalRecord,
    ControlNote,
    Firm,
    IndustryScope,
    Peer,
    Problem,
    Result,
    Task,
    Taxonomy,
    VariableSet,
)
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.operations.packs import bundle, industry_of


def approved_peers(peers: list[Peer], firms: list[Firm]) -> list[dict[str, Any]]:
    """Approved peers that are public firms, without anything measured against the founder."""
    public = {f.firm_id: f for f in firms if f.company_id is None}
    return [
        {
            "firm_id": p.firm_id,
            "name": public[p.firm_id].name,
            "country": public[p.firm_id].country,
            "role": p.role,
            "sources": sorted({e.source_ref for e in p.evidence if e.source_ref.startswith("https://")}),
        }
        for p in sorted(peers, key=lambda p: p.firm_id)
        if p.approved and p.decision == "include" and p.firm_id in public
    ]


def variable_set(variables: VariableSet | None) -> dict[str, list[str]] | None:
    if variables is None or not variables.approved:
        return None
    return {"inputs": variables.inputs, "outputs": variables.outputs, "conditions": variables.conditions}


def technology_taxonomy(taxonomy: Taxonomy | None) -> list[dict[str, Any]] | None:
    """Only an approved list may be reused."""
    if taxonomy is None or not taxonomy.approved:
        return None
    return [
        {"id": c["id"], "name": c["name"], "weight": c["weight"], "terms": c["terms"]}
        for c in taxonomy.capabilities
        if not c.get("proposed")
    ]


class PackBuilder(BaseAgent):
    manifest = manifest(
        "M26.1",
        "Pack Builder",
        "worker",
        "ApprovalRecord IndustryScope Firm Peer VariableSet Taxonomy",
        "ControlNote",
    )
    sub_agents = {
        "Approved peers": approved_peers,
        "Variable set": variable_set,
        "Technology taxonomy": technology_taxonomy,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        passed = {a.gate for a in ctx.read(ApprovalRecord) if a.decision != "reject"}
        industry = industry_of(ctx.latest(IndustryScope))
        if not {"C1", "C2"} <= passed or industry is None:
            return Result.missing("approved scope and peers")
        peers = approved_peers(ctx.read(Peer), ctx.read(Firm))
        variables = variable_set(ctx.latest(VariableSet))
        if not peers or variables is None:
            return Result.missing("approved peers and variables")
        taxonomy = technology_taxonomy(ctx.latest(Taxonomy))
        body = {"industry": industry, "peers": peers, "variables": variables, "taxonomy": taxonomy}
        note = ControlNote(agent_id="M26.1", topic="pack_draft", values={"body": body, "signature": bundle(body)[1]})
        if taxonomy is None:
            message = "The technology list is not approved, so the pack leaves it out"
            return Result.of([note], [Problem(code="not_approved", message=message, subject="taxonomy")])
        return Result.of([note])
