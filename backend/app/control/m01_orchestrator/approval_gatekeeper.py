from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ValidationError

from app.contracts import (
    ApprovalRecord,
    Claim,
    CodeMatch,
    IndustryScope,
    Peer,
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


def c1_view(ctx: Context) -> dict[str, Any]:
    """Scope and variables for approval."""
    scope, variables = ctx.latest(IndustryScope), ctx.latest(VariableSet)
    return {
        "gate": "C1",
        "scope": scope.model_dump(mode="json") if scope else None,
        "variables": variables.model_dump(mode="json") if variables else None,
        "thresholds_calibrated": bool(ctx.config.load("thresholds")["calibrated"]),
        "codes_reviewed": bool(ctx.config.load("scope/codes")["reviewed"]),
        "editable": ["product", "codes", "inputs", "outputs"],
    }


def c2_view(ctx: Context) -> dict[str, Any]:
    """Peer list with evidence for approval."""
    peers = [p.model_dump(mode="json") for p in ctx.read(Peer)]
    return {
        "gate": "C2",
        "peers": peers,
        "without_evidence": [p["firm_id"] for p in peers if p["decision"] == "include" and not p["evidence"]],
        "thresholds_calibrated": bool(ctx.config.load("thresholds")["calibrated"]),
        "editable": ["include", "exclude"],
    }


def c3_view(ctx: Context) -> dict[str, Any]:
    """Report blocks and flagged claims for approval."""
    blocks = sorted(ctx.read(ReportBlock), key=lambda b: b.order)
    flagged = [v.model_dump(mode="json") for v in ctx.read(Verdict) if v.decision != "pass"]
    return {
        "gate": "C3",
        "blocks": [{"order": b.order, "section": b.section, "title": b.title} for b in blocks],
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
        "IndustryScope VariableSet Peer ReportBlock Claim Verdict",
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
