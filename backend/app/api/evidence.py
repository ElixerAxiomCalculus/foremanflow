from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import Svc
from app.contracts import AnalysisResult, Fact, Observation, RawDocument, Record, ReviewItem, TechObservation
from app.core.errors import InvalidField, NotFound, OutOfOrder
from app.nlp.quantities import parse_number

router = APIRouter(tags=["evidence"])


class EvidenceView(BaseModel):
    record_id: str
    record_type: str
    source: str | None
    page: str | None
    quote: str | None
    tier: int | None
    synthetic: bool
    record: dict[str, Any]


class ReviewDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["accept", "correct", "reject"]
    correction: dict[str, Any] = Field(default_factory=dict)
    actor: str = Field(default="reviewer", max_length=80)


class ReviewList(BaseModel):
    open: int
    items: list[ReviewItem]


def origin_of(record: Record) -> tuple[str | None, str | None, str | None, int | None]:
    """Source, place, quote and tier of any record that has them."""
    if isinstance(record, Observation):
        p = record.provenance
        return p.source_ref, p.locator, p.quote, int(p.tier)
    if isinstance(record, Fact):
        return record.source_ref, None, record.quote, int(record.tier)
    if isinstance(record, TechObservation):
        return record.source_ref, None, record.quote, int(record.tier)
    if isinstance(record, RawDocument):
        return record.origin, None, None, int(record.tier)
    if isinstance(record, AnalysisResult):
        return f"computed by {record.agent_id} on {record.snapshot_id}", None, None, None
    return None, None, None, None


@router.get("/evidence/{record_id}")
def evidence(record_id: str, svc: Svc) -> EvidenceView:
    record = svc.store.get(record_id)
    if record is None:
        raise NotFound("record not found")
    source, page, quote, tier = origin_of(record)
    return EvidenceView(
        record_id=record.id,
        record_type=record.record_type,
        source=source,
        page=page,
        quote=quote,
        tier=tier,
        synthetic=record.synthetic,
        record=record.model_dump(mode="json"),
    )


@router.get("/reviews")
def reviews(svc: Svc, company_id: str | None = None, status: Literal["open", "all"] = "open") -> ReviewList:
    items = svc.store.find(ReviewItem, company_id=company_id)
    waiting = [i for i in items if i.status == "open"]
    return ReviewList(open=len(waiting), items=waiting if status == "open" else items)


@router.post("/reviews/{item_id}")
def decide(item_id: str, body: ReviewDecision, svc: Svc) -> ReviewItem:
    """Save a person's decision; a correction adds a new row beside the old one."""
    item = svc.store.get(item_id)
    if not isinstance(item, ReviewItem):
        raise NotFound("review item not found")
    if item.status != "open" or any(i.supersedes == item_id for i in svc.store.find(ReviewItem, history=True)):
        raise OutOfOrder("this item is already decided")
    if body.decision == "correct" and not body.correction:
        raise InvalidField("a correction needs a value")
    records: list[Record] = []
    target = svc.store.get(str(item.payload.get("observation_id") or ""))
    if isinstance(target, Observation) and body.decision != "accept":
        value = target.value
        if body.decision == "correct":
            read = parse_number(str(body.correction.get("value", "")))
            if read is None:
                raise InvalidField("the corrected value is not a number")
            value = read
        flags = [
            *target.flags,
            "corrected by a person" if body.decision == "correct" else "rejected by a person",
        ]
        stage: Any = "verified" if body.decision == "correct" else "raw"
        records.append(target.revise(value=value, flags=flags, stage=stage))
    status: Any = {"accept": "accepted", "correct": "corrected", "reject": "rejected"}[body.decision]
    decided = item.revise(status=status, decision=body.model_dump())
    svc.store.add([*records, decided])
    return decided
