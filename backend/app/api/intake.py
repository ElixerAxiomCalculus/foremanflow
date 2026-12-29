from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import Svc
from app.intake.m03_company_intake.intake_interviewer import unit_of

router = APIRouter(prefix="/intake", tags=["companies"])


class FormField(BaseModel):
    id: str
    label: str
    kind: Literal["money", "number", "percent", "text", "choice", "list", "flag"]
    unit: str | None
    options: list[str]
    signed: bool
    # Set when the field fits only a company that sells goods.
    only: Literal["goods"] | None = None


class FormGroup(BaseModel):
    id: str
    label: str
    fields: list[FormField]


class FormStage(BaseModel):
    id: str
    label: str
    required: list[str]


class IntakeForm(BaseModel):
    stages: list[FormStage]
    groups: list[FormGroup]


@router.get("/form")
def form(svc: Svc) -> IntakeForm:
    """The company form as the frontend draws it."""
    table: dict[str, Any] = svc.config.load("intake")
    money = svc.config.get("variables", "canonical_unit")

    def field(name: str, spec: dict[str, Any]) -> FormField:
        return FormField(
            id=name,
            label=spec["label"],
            kind=spec["kind"],
            unit=unit_of(spec, money),
            options=spec.get("options", []),
            signed=spec.get("signed", False),
            only=spec.get("only"),
        )

    return IntakeForm(
        stages=[FormStage(id=k, **v) for k, v in table["stages"].items()],
        groups=[
            FormGroup(id=k, label=v["label"], fields=[field(n, s) for n, s in v["fields"].items()])
            for k, v in table["groups"].items()
        ],
    )
