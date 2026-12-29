from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ValidationError

from app.analysis.panel_cells import last_sales
from app.contracts import (
    ApprovalRecord,
    Claim,
    CodeMatch,
    IndustryScope,
    Observation,
    Peer,
    PeerGroup,
    Record,
    ReportBlock,
    Result,
    Task,
    VariableSet,
    Verdict,
)
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.errors import InvalidField
from app.domain.industry import is_bearings

# The role tells the size within the panel; it says nothing about efficiency.
SIZES = {"leader": "large", "mid_tier": "medium", "small": "small"}


class ScopeEdits(BaseModel):
    product: str = ""
    codes: list[CodeMatch] = []
    inputs: list[str] = []
    outputs: list[str] = []


class PeerEdits(BaseModel):
    include: list[str] = []
    exclude: list[str] = []


def check_shape(edits: dict[str, Any], shape: type[BaseModel]) -> None:
    """Refuse edits of a wrong type and name each place."""
    try:
        shape.model_validate(edits)
    except ValidationError as error:
        findings = [{"field": ".".join(map(str, e["loc"])), "problem": e["msg"], "hard": True} for e in error.errors()]
        raise InvalidField("some edits have the wrong shape", findings=findings) from error


def code_note(scope: IndustryScope | None, gaps: dict[str, list[str]]) -> str | None:
    """Why the industry code is missing or not sure, in plain words."""
    if scope is None or (scope.codes and scope.decision == "accepted"):
        return None
    if scope.decision == "rejected" and not scope.codes:
        return "The list of codes holds only manufacturers, so none is suggested for software or services."
    reason = next((r for r, parts in gaps.items() if any("industry code" in p for p in parts)), None)
    if scope.codes:
        return (
            f"These codes come from a word search only, because {reason}."
            if reason
            else "The agent is not sure about these codes."
        )
    if reason:
        return f"No industry code was suggested, because {reason}."
    return "No code of the list fits this product. The list covers only some manufacturers."


def c1_view(ctx: Context) -> dict[str, Any]:
    """Scope and variables for approval."""
    scope, variables = ctx.latest(IndustryScope), ctx.latest(VariableSet)
    return {
        "gate": "C1",
        "scope": scope.model_dump(mode="json") if scope else None,
        "variables": variables.model_dump(mode="json") if variables else None,
        "thresholds_calibrated": bool(ctx.config.load("thresholds")["calibrated"]),
        "codes_reviewed": bool(ctx.config.load("scope/codes")["reviewed"]),
        "code_note": code_note(scope, ctx.without_models()),
        "technology_covered": is_bearings(scope),
        "without_models": ctx.without_models(),
        "editable": ["product", "codes", "inputs", "outputs"],
    }


def c2_view(ctx: Context) -> dict[str, Any]:
    """Peer list with evidence for approval."""
    unit = ctx.config.get("variables", "canonical_unit")
    sales = last_sales([o for o in ctx.read(Observation) if o.company_id is None], unit)
    peers = []
    for p in ctx.read(Peer):
        value, year = sales.get(p.firm_id, (None, None))
        peers.append(p.model_dump(mode="json") | {"size": SIZES.get(p.role), "sales": value, "sales_year": year})
    group = ctx.services.store.get(ctx.group_id) if ctx.group_id else None
    return {
        "gate": "C2",
        "group": {"id": group.id, "name": group.name} if isinstance(group, PeerGroup) else None,
        "sales_unit": unit,
        "without_models": ctx.without_models(),
        "peers": peers,
        "without_evidence": [p["firm_id"] for p in peers if p["decision"] == "include" and not p["evidence"]],
        "thresholds_calibrated": bool(ctx.config.load("thresholds")["calibrated"]),
        "editable": ["include", "exclude"],
    }


def c3_view(ctx: Context) -> dict[str, Any]:
    """The complete draft report and its flagged claims."""
    blocks = sorted(ctx.read(ReportBlock), key=lambda b: b.order)
    flagged = [v.model_dump(mode="json") for v in ctx.read(Verdict) if v.decision != "pass"]
    return {
        "gate": "C3",
        "blocks": [b.model_dump(mode="json", exclude={"company_id", "run_id", "supersedes"}) for b in blocks],
        "claims": len(ctx.read(Claim)),
        "flagged": flagged[:50],
        "editable": ["note"],
    }


VIEWS = {"C1": c1_view, "C2": c2_view, "C3": c3_view}


def apply_c1(ctx: Context, edits: dict[str, Any]) -> list[Record]:
    check_shape(edits, ScopeEdits)
    out: list[Record] = []
    scope, variables = ctx.latest(IndustryScope), ctx.latest(VariableSet)
    if scope:
        scoped = {k: edits[k] for k in ("product", "codes") if k in edits}
        out.append(scope.revise(**scoped, approved=True, decision="accepted"))
    if variables:
        changes = {k: edits[k] for k in ("inputs", "outputs") if k in edits}
        known = set(ctx.config.load("variables")["variables"])
        unknown = {v for values in changes.values() for v in values} - known
        if unknown:
            raise InvalidField(f"unknown variables {sorted(unknown)}")
        out.append(variables.revise(**changes, approved=True))
    return out


def apply_c2(ctx: Context, edits: dict[str, Any]) -> list[Record]:
    check_shape(edits, PeerEdits)
    include, exclude = set(edits.get("include", [])), set(edits.get("exclude", []))
    peers = ctx.read(Peer)
    unknown = (include | exclude) - {p.firm_id for p in peers}
    if unknown:
        raise InvalidField(f"unknown firms {sorted(unknown)}")
    out: list[Record] = []
    for peer in peers:
        decision, reason = peer.decision, peer.reason
        if peer.firm_id in include:
            decision, reason = "include", "added by the approver"
        elif peer.firm_id in exclude:
            decision, reason = "exclude", "removed by the approver"
        out.append(peer.revise(decision=decision, reason=reason, approved=True))
    return out


class ApprovalGatekeeper(BaseAgent):
    manifest = manifest(
        "M01.4",
        "Approval Gatekeeper",
        "human",
        "IndustryScope VariableSet Peer Observation ReportBlock Claim Verdict",
        "ApprovalRecord IndustryScope VariableSet Peer",
    )
    sub_agents = {"C1 scope and variables": c1_view, "C2 peer list": c2_view, "C3 final report": c3_view}

    async def run(self, task: Task, ctx: Context) -> Result:
        gate = task.params["gate"]
        decision: dict[str, Any] | None = task.params.get("decision")
        if decision is None:
            return Result(status="needs_human")
        record = ApprovalRecord(gate=gate, **decision)
        out: list[Record] = [record]
        if record.decision != "reject":
            if gate == "C1":
                out += apply_c1(ctx, record.edits)
            elif gate == "C2":
                out += apply_c2(ctx, record.edits)
        return Result.of(out)
