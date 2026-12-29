from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from enum import IntEnum
from typing import Any, Literal, Self
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field


class SourceTier(IntEnum):
    STRUCTURED = 1
    DOCUMENT = 2
    OPEN_WEB = 3


Kind = Literal["llm", "small_model", "worker", "engine", "human"]
Status = Literal["ok", "partial", "failed", "needs_human"]
FigureStatus = Literal["actual", "estimate", "plan"]
Basis = Literal["standalone", "consolidated", "unknown"]


def new_id() -> str:
    return uuid4().hex


def utc_now() -> datetime:
    return datetime.now(UTC)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Record(Strict):
    """Base of everything agents exchange through the repository."""

    id: str = Field(default_factory=new_id)
    created_at: datetime = Field(default_factory=utc_now)
    company_id: str | None = None
    run_id: str | None = None
    supersedes: str | None = None
    synthetic: bool = False
    # The peer group that a shared record belongs to, or that a company or a run uses.
    group_id: str | None = None

    @property
    def record_type(self) -> str:
        return type(self).__name__

    def revise(self, **changes: Any) -> Self:
        """New version of this record that points to the old one."""
        keep = {n: getattr(self, n) for n in type(self).model_fields if n not in ("id", "created_at")}
        return type(self)(**keep | changes | {"supersedes": self.id})


class Provenance(Strict):
    tier: SourceTier
    source_ref: str
    locator: str | None = None
    box: tuple[float, float, float, float] | None = None
    method: Literal["api", "database_export", "pdf_table", "html_text", "manual", "computed"]
    extracted_at: datetime = Field(default_factory=utc_now)
    confidence: float = Field(ge=0, le=1)
    licence: str = "unspecified"
    document_id: str | None = None
    quote: str | None = None


class Problem(Strict):
    code: str
    message: str
    subject: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class Usage(Strict):
    calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    seconds: float = 0.0
    retries: int = 0

    def plus(self, other: Usage) -> Usage:
        return Usage(
            calls=self.calls + other.calls,
            tokens_in=self.tokens_in + other.tokens_in,
            tokens_out=self.tokens_out + other.tokens_out,
            seconds=self.seconds + other.seconds,
            retries=self.retries + other.retries,
        )


class Quantity(Strict):
    value: Decimal
    unit: str
    raw: str
