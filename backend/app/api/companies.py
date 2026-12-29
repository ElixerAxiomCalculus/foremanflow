from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import Limit, Offset, Runs, Svc, company_or_404
from app.contracts import CompanyProfile, ControlNote, Figure, RunState, new_id
from app.core.errors import InvalidField, OutOfOrder
from app.intake.m03_company_intake.field_validator import validate
from app.intake.m03_company_intake.form import fields
from app.repository.groups import group_of, own_group
from app.repository.removal import remove_company

router = APIRouter(tags=["companies"])


class CompanyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    company_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,64}$")
    name: str = Field(min_length=1, max_length=200)
    stage: Literal["operating", "new_line", "plan_only"] = "operating"
    products: list[str] = Field(default_factory=list, max_length=50)
    processes: list[str] = Field(default_factory=list, max_length=100)
    markets: list[str] = Field(default_factory=list, max_length=50)
    sites: list[str] = Field(default_factory=list, max_length=50)
    attributes: dict[str, str | float | bool | None] = Field(default_factory=dict)
    figures: list[Figure] = Field(default_factory=list, max_length=2000)
    technology: dict[str, int | None] = Field(default_factory=dict)
    synthetic: bool = False
    # The peer group of the company; without one it keeps its group, or gets its own.
    group_id: str | None = None


class CompanySaved(BaseModel):
    company_id: str
    group_id: str | None
    version: int
    warnings: list[dict[str, Any]]


class CompanySummary(BaseModel):
    company_id: str
    name: str
    stage: str
    version: int
    synthetic: bool
    saved_at: datetime


class CompanyList(BaseModel):
    companies: list[CompanySummary]
    total: int


class ChatIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=2000)
    company_id: str | None = None


class ChatOut(BaseModel):
    question: str
    next: dict[str, Any] | None
    proposed: list[dict[str, Any]]
    mode: Literal["chat", "form"]


class CompanyRemoved(BaseModel):
    company_id: str
    runs: int
    files: int


@router.post("/companies/{company_id}/removal")
def delete_company(company_id: str, svc: Svc) -> CompanyRemoved:
    """Delete a company for good, with its runs, private files, saved states and the backups that hold it."""
    company_or_404(svc, company_id)
    if any(r.company_id == company_id for r in svc.store.runs(("queued", "running", "resuming"))):
        raise OutOfOrder("a run of this company is still moving; stop it first")
    return CompanyRemoved(company_id=company_id, **remove_company(svc, company_id))


@router.post("/companies", status_code=201)
def save_company(body: CompanyIn, svc: Svc, response: Response) -> CompanySaved:
    company_id = body.company_id or new_id()
    old = svc.store.find(CompanyProfile, company_id=company_id)
    profile = CompanyProfile(**body.model_dump(exclude={"company_id"}), company_id=company_id)
    unknown = set(body.attributes) - set(fields(svc.config.load("intake")))
    if unknown:
        raise InvalidField("unknown attributes", fields=sorted(unknown))
    found = validate(profile, svc.config.load("intake"), svc.config.load("variables"))
    if hard := [f for f in found if f["hard"]]:
        raise InvalidField("some figures are not valid", findings=hard)
    if old:
        if old[-1].synthetic != body.synthetic:
            raise InvalidField("a company cannot switch between real and synthetic")
        profile = profile.model_copy(update={"version": old[-1].version + 1, "supersedes": old[-1].id})
        response.status_code = 200
    if body.group_id:
        group_id: str | None = group_of(svc.store, body.group_id, body.synthetic).id
    else:
        group_id = old[-1].group_id if old else own_group(svc.store, body.name, body.synthetic).id
    profile = profile.model_copy(update={"group_id": group_id})
    svc.store.add([profile])
    return CompanySaved(company_id=company_id, group_id=group_id, version=profile.version, warnings=found)


@router.get("/companies")
def list_companies(svc: Svc, limit: Limit = 50, offset: Offset = 0) -> CompanyList:
    found, total = svc.store.company_page(limit, offset)
    keys = {"company_id", "name", "stage", "version", "synthetic"}
    rows = [CompanySummary(**p.model_dump(include=keys), saved_at=p.created_at) for p in found]
    return CompanyList(companies=rows, total=total)


@router.get("/companies/{company_id}")
def read_company(company_id: str, svc: Svc) -> CompanyProfile:
    return company_or_404(svc, company_id)


@router.post("/chat/intake")
def chat(body: ChatIn, svc: Svc, runs: Runs) -> ChatOut:
    """One message in; the next question and proposed fields out."""
    profile = company_or_404(svc, body.company_id) if body.company_id else None
    synthetic = profile.synthetic if profile else False
    run_id = f"chat-{new_id()}"
    state = RunState(
        run_id=run_id,
        company_id=body.company_id or run_id,
        synthetic=synthetic,
        group_id=profile.group_id if profile else None,
    )
    summary = runs.run_agent("M03.1", state, {"message": body.message})
    notes = svc.store.find(ControlNote, run_id=run_id)
    values = notes[-1].values if notes else {"question": "Please use the form.", "next": None, "proposed": []}
    mode: Any = "form" if summary["problems"] or not notes else "chat"
    return ChatOut(question=values["question"], next=values["next"], proposed=values["proposed"], mode=mode)
