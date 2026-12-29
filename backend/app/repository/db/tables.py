from __future__ import annotations

from sqlalchemy import DDL, Float, Index, Integer, String, Text, event
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class RecordColumns:
    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    type: Mapped[str] = mapped_column(String(40), index=True)
    company_id: Mapped[str | None] = mapped_column(String(64), index=True)
    run_id: Mapped[str | None] = mapped_column(String(64), index=True)
    firm_id: Mapped[str | None] = mapped_column(String(120), index=True)
    synthetic: Mapped[int] = mapped_column(Integer, default=0)
    supersedes: Mapped[str | None] = mapped_column(String(64), index=True)
    created_at: Mapped[str] = mapped_column(String(40))
    payload: Mapped[str] = mapped_column(Text)


class SharedRecord(RecordColumns, Base):
    """Peer and public data, reusable between runs."""

    __tablename__ = "shared_records"
    group_id: Mapped[str | None] = mapped_column(String(64), index=True)


class CompanyRecord(RecordColumns, Base):
    """The founder's own data, keyed by company."""

    __tablename__ = "company_records"


class RunRecord(RecordColumns, Base):
    """Everything one run produced."""

    __tablename__ = "run_records"


class RunRow(Base):
    __tablename__ = "runs"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    company_id: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(20))
    step: Mapped[int] = mapped_column(Integer, default=0)
    pending_gate: Mapped[str | None] = mapped_column(String(4))
    payload: Mapped[str] = mapped_column(Text)
    idempotency_key: Mapped[str | None] = mapped_column(String(128))
    __table_args__ = (Index("ux_run_idempotency", "company_id", "idempotency_key", unique=True),)


class DoneTask(Base):
    """Marks finished work so a resumed run never repeats it."""

    __tablename__ = "done_tasks"
    key: Mapped[str] = mapped_column(String(160), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(20))
    summary: Mapped[str] = mapped_column(Text)


class TraceRow(Base):
    __tablename__ = "traces"
    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str | None] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(20), index=True)
    step: Mapped[int] = mapped_column(Integer, default=0)
    agent_id: Mapped[str | None] = mapped_column(String(10), index=True)
    status: Mapped[str] = mapped_column(String(20))
    seconds: Mapped[float] = mapped_column(Float, default=0.0)
    tokens: Mapped[int] = mapped_column(Integer, default=0)
    input_hash: Mapped[str] = mapped_column(String(64), default="")
    payload: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[str] = mapped_column(String(40))


class CounterRow(Base):
    """Quota counters for outside sources."""

    __tablename__ = "counters"
    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    amount: Mapped[float] = mapped_column(Float, default=0.0)


for table in (SharedRecord, CompanyRecord, RunRecord):
    name = table.__tablename__
    for verb in ("UPDATE", "DELETE"):
        event.listen(
            table.__table__,
            "after_create",
            DDL(
                f"CREATE TRIGGER IF NOT EXISTS {name}_no_{verb.lower()} BEFORE {verb} ON {name} "
                "BEGIN SELECT RAISE(ABORT, 'append-only table'); END"
            ),
        )
