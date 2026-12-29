from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, ConfigDict, Field
from sse_starlette import EventSourceResponse, ServerSentEvent

from app.api.deps import Limit, Offset, Runs, Svc, company_or_404, run_or_404
from app.contracts import ReportBlock, RunState, Usage
from app.control.m01_orchestrator.service import ENDED

router = APIRouter(prefix="/runs", tags=["runs"])
Status = Literal["queued", "running", "waiting", "resuming", "finished", "failed", "rejected", "cancelled"]


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    company_id: str
    goals: list[str] = Field(default_factory=list, max_length=10)
    depth: Literal["brief", "full"] = "full"
    seed: int = Field(default=7, ge=0, le=2**31 - 1)
    offline: bool = False
    question: str | None = Field(default=None, max_length=500)


class RunAccepted(BaseModel):
    run_id: str
    status: str


class RunView(BaseModel):
    run_id: str
    company_id: str
    status: str
    step: int
    step_name: str
    pending_approval: dict[str, Any] | None
    usage: Usage
    message: str


class RunSummary(BaseModel):
    run_id: str
    company_id: str
    status: str
    step: int
    step_name: str
    pending_gate: str | None
    synthetic: bool
    created_at: datetime


class RunList(BaseModel):
    runs: list[RunSummary]
    total: int


class ApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approve", "edit", "reject"]
    edits: dict[str, Any] = Field(default_factory=dict)
    actor: str = Field(default="founder", max_length=80)
    note: str = Field(default="", max_length=1000)


def step_name(steps: dict[int, Any], step: int) -> str:
    return str(steps[step]["name"]) if step else "Queued"


@router.post("", status_code=202)
def start(
    body: RunRequest,
    svc: Svc,
    runs: Runs,
    idempotency_key: Annotated[str | None, Header(max_length=128)] = None,
) -> RunAccepted:
    profile = company_or_404(svc, body.company_id)
    state = RunState(**body.model_dump(), synthetic=profile.synthetic, group_id=profile.group_id)
    state = runs.create(state, idempotency_key)
    return RunAccepted(run_id=str(state.run_id), status=state.status)


@router.get("")
def list_runs(
    svc: Svc, company_id: str | None = None, status: Status | None = None, limit: Limit = 50, offset: Offset = 0
) -> RunList:
    steps = svc.config.load("pipeline")["steps"]
    found, total = svc.store.run_page(company_id, status, limit, offset)
    keys = {"run_id", "company_id", "status", "step", "pending_gate", "synthetic", "created_at"}
    rows = [RunSummary(**s.model_dump(include=keys), step_name=step_name(steps, s.step)) for s in found]
    return RunList(runs=rows, total=total)


@router.post("/{run_id}/cancel")
def cancel(run_id: str, svc: Svc, runs: Runs) -> RunAccepted:
    run_or_404(svc, run_id)
    return RunAccepted(run_id=run_id, status=runs.cancel(run_id).status)


@router.get("/{run_id}")
def view(run_id: str, svc: Svc, runs: Runs) -> RunView:
    state = run_or_404(svc, run_id)
    steps = svc.config.load("pipeline")["steps"]
    return RunView(
        run_id=run_id,
        company_id=str(state.company_id),
        status=state.status,
        step=state.step,
        step_name=step_name(steps, state.step),
        pending_approval=runs.pending(run_id),
        usage=state.usage,
        message=state.message,
    )


@router.post("/{run_id}/approvals/{gate}", status_code=202)
def approve(run_id: str, gate: Literal["C1", "C2", "C3"], body: ApprovalRequest, svc: Svc, runs: Runs) -> RunAccepted:
    run_or_404(svc, run_id)
    runs.check_edits(run_id, gate, body.edits)
    state = runs.approve(run_id, gate, body.model_dump())
    return RunAccepted(run_id=run_id, status=state.status)


@router.get("/{run_id}/events")
async def events(
    run_id: str, request: Request, svc: Svc, last_event_id: Annotated[str | None, Header()] = None
) -> EventSourceResponse:
    run_or_404(svc, run_id)
    after = int(last_event_id) if last_event_id and last_event_id.isdigit() else 0
    beat = svc.config.get("budgets", "heartbeat_seconds", default=15)
    return EventSourceResponse(_stream(run_id, after, request, svc), ping=beat)


async def _stream(run_id: str, after: int, request: Request, svc: Any) -> AsyncIterator[ServerSentEvent]:
    """Trace rows in order, then the report blocks, then an end mark."""
    while not await request.is_disconnected():
        state = svc.store.run(run_id)
        for row in svc.store.traces(run_id, after=after, kinds=("run", "step", "agent", "block")):
            after = row["seq"]
            data = {k: row[k] for k in ("kind", "step", "agent_id", "status", "created_at")}
            if row["kind"] == "block":
                block = svc.store.get(row["payload"]["block_id"])
                data["block"] = block.model_dump(mode="json") if isinstance(block, ReportBlock) else None
            elif row["kind"] != "agent":
                data |= row["payload"]
            yield ServerSentEvent(json.dumps(data, ensure_ascii=False), event=row["kind"], id=str(row["seq"]))
        if state.status in ENDED:
            yield ServerSentEvent(json.dumps({"status": state.status}), event="end")
            return
        await asyncio.sleep(0.25)
