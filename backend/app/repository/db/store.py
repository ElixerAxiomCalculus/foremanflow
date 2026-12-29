from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from typing import Any, TypeVar, cast

from sqlalchemy import Engine, func, select, union_all
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.contracts import RECORD_TYPES, CompanyProfile, RawDocument, Record, RunState, utc_now
from app.repository.db.session import make_sessions
from app.repository.db.tables import (
    CompanyRecord,
    CounterRow,
    DoneTask,
    RunRecord,
    RunRow,
    SharedRecord,
    TraceRow,
)

R = TypeVar("R", bound=Record)
Table = type[SharedRecord] | type[CompanyRecord] | type[RunRecord]

EVERY = "*"
SHARED = {
    "PeerGroup",
    "Firm",
    "RawDocument",
    "DocumentLabel",
    "ParsedDocument",
    "SectionMap",
    "Chunk",
    "Observation",
    "Fact",
    "TechObservation",
    "Edge",
    "Taxonomy",
    "IndustryPack",
}
PRIVATE = {"CompanyProfile"}


class Store:
    """All database access goes through this class."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.sessions = make_sessions(engine)

    def table_for(self, record: Record) -> Table:
        name = record.record_type
        if name in PRIVATE or (name in SHARED and record.company_id is not None):
            return CompanyRecord
        return SharedRecord if name in SHARED else RunRecord

    def add(self, records: Iterable[Record], session: Session | None = None) -> None:
        items = list(records)
        if session is not None:
            self._insert(items, session)
            return
        with self.sessions.begin() as own:
            self._insert(items, own)

    def _insert(self, records: list[Record], session: Session) -> None:
        rows: dict[Table, list[dict[str, Any]]] = {}
        for record in records:
            table = self.table_for(record)
            rows.setdefault(table, []).append(
                {
                    "id": record.id,
                    "type": record.record_type,
                    "company_id": record.company_id,
                    "run_id": record.run_id,
                    "firm_id": getattr(record, "firm_id", None),
                    "synthetic": int(record.synthetic),
                    "supersedes": record.supersedes,
                    "created_at": record.created_at.isoformat(),
                    "payload": record.model_dump_json(),
                }
                | ({"group_id": record.group_id} if table is SharedRecord else {})
            )
        for table, values in rows.items():
            session.execute(sqlite_insert(table).on_conflict_do_nothing(index_elements=["id"]), values)

    def find(
        self,
        kind: type[R],
        *,
        company_id: str | None = None,
        run_id: str | None = None,
        firm_id: str | None = None,
        synthetic: bool | None = None,
        history: bool = False,
        group_id: str | None = EVERY,
    ) -> list[R]:
        """Current rows in insertion order; superseded rows only with history, shared ones only of the asked group."""
        name = kind.__name__
        tables: list[Table] = []
        if name in SHARED:
            tables.append(SharedRecord)
        if name in PRIVATE or (name in SHARED and company_id is not None):
            tables.append(CompanyRecord)
        if name not in SHARED and name not in PRIVATE:
            tables.append(RunRecord)
        found: list[R] = []
        with self.sessions() as session:
            for table in tables:
                query = select(table).where(table.type == name).order_by(table.seq)
                if table is CompanyRecord:
                    query = query.where(table.company_id == company_id)
                if table is RunRecord:
                    if run_id is not None:
                        query = query.where(table.run_id == run_id)
                    if company_id is not None:
                        query = query.where(table.company_id == company_id)
                if table is SharedRecord and group_id != EVERY:
                    query = query.where(SharedRecord.group_id.is_not_distinct_from(group_id))
                if firm_id is not None:
                    query = query.where(table.firm_id == firm_id)
                if synthetic is not None:
                    query = query.where(table.synthetic == int(synthetic))
                rows: list[Any] = list(session.scalars(query))
                replaced = {row.supersedes for row in rows if row.supersedes}
                found += [kind.model_validate_json(row.payload) for row in rows if history or row.id not in replaced]
        return found

    def get(self, record_id: str) -> Record | None:
        with self.sessions() as session:
            for table in (SharedRecord, CompanyRecord, RunRecord):
                row: Any = session.scalars(select(table).where(table.id == record_id)).first()
                if row is not None:
                    return RECORD_TYPES[row.type].model_validate_json(row.payload)
        return None

    def save_run(self, state: RunState, key: str | None = None) -> None:
        run_id, company_id = cast(str, state.run_id), cast(str, state.company_id)
        with self.sessions.begin() as session:
            row = session.get(RunRow, run_id)
            if row is None:
                row = RunRow(id=run_id, company_id=company_id, idempotency_key=key)
                session.add(row)
            row.status, row.step, row.pending_gate = state.status, state.step, state.pending_gate
            row.payload = state.model_dump_json()

    def run(self, run_id: str) -> RunState | None:
        with self.sessions() as session:
            row = session.get(RunRow, run_id)
            return RunState.model_validate_json(row.payload) if row else None

    def runs(self, statuses: Sequence[str] = ()) -> list[RunState]:
        with self.sessions() as session:
            query = select(RunRow)
            if statuses:
                query = query.where(RunRow.status.in_(statuses))
            return [RunState.model_validate_json(row.payload) for row in session.scalars(query)]

    def run_page(
        self, company_id: str | None, status: str | None, limit: int, offset: int
    ) -> tuple[list[RunState], int]:
        """Newest runs first, with the number of all matches."""
        query = select(RunRow)
        if company_id:
            query = query.where(RunRow.company_id == company_id)
        if status:
            query = query.where(RunRow.status == status)
        newest = (func.json_extract(RunRow.payload, "$.created_at").desc(), RunRow.id)
        with self.sessions() as session:
            total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
            rows = session.scalars(query.order_by(*newest).limit(limit).offset(offset))
            return [RunState.model_validate_json(r.payload) for r in rows], total

    def company_page(self, limit: int, offset: int) -> tuple[list[CompanyProfile], int]:
        """Latest profile of each company, last saved first."""
        latest = (
            select(func.max(CompanyRecord.seq).label("seq"))
            .where(CompanyRecord.type == "CompanyProfile")
            .group_by(CompanyRecord.company_id)
            .subquery()
        )
        with self.sessions() as session:
            total = session.scalar(select(func.count()).select_from(latest)) or 0
            query = select(CompanyRecord).join(latest, CompanyRecord.seq == latest.c.seq)
            rows = session.scalars(query.order_by(CompanyRecord.seq.desc()).limit(limit).offset(offset))
            return [CompanyProfile.model_validate_json(r.payload) for r in rows], total

    def companies_by_group(self) -> dict[str, list[str]]:
        """Names of the companies that use each peer group now."""
        out: dict[str, list[str]] = {}
        for profile in self.company_page(100_000, 0)[0]:
            if profile.group_id:
                out.setdefault(profile.group_id, []).append(profile.name)
        return out

    def import_page(
        self,
        company_id: str | None,
        synthetic: bool | None,
        kind: str | None,
        limit: int,
        offset: int,
        group_id: str | None = EVERY,
    ) -> tuple[list[RawDocument], int]:
        """Files people brought in, newest first; private ones only for their own company."""

        def files(table: Table) -> Any:
            # A file that a run fetched carries the id of that run.
            query = select(table.id, table.created_at, table.payload).where(
                table.type == "RawDocument",
                table.run_id.is_(None),
                func.json_extract(table.payload, "$.doc_type") != "withdrawn",
                table.id.not_in(select(table.supersedes).where(table.supersedes.is_not(None))),
            )
            if synthetic is not None:
                query = query.where(table.synthetic == int(synthetic))
            if table is SharedRecord and group_id != EVERY:
                query = query.where(SharedRecord.group_id.is_not_distinct_from(group_id))
            if kind:
                query = query.where(func.json_extract(table.payload, "$.doc_type") == kind)
            return query

        parts = [files(SharedRecord)]
        if company_id:
            parts.append(files(CompanyRecord).where(CompanyRecord.company_id == company_id))
        found = union_all(*parts).subquery()
        with self.sessions() as session:
            total = session.scalar(select(func.count()).select_from(found)) or 0
            query = select(found.c.payload).order_by(found.c.created_at.desc(), found.c.id).limit(limit).offset(offset)
            return [RawDocument.model_validate_json(p) for p in session.scalars(query)], total

    def last_results(self, run_ids: Sequence[str]) -> dict[str, dict[str, Any]]:
        """Newest agent summary of each run."""
        with self.sessions() as session:
            query = select(TraceRow.run_id, TraceRow.payload).where(
                TraceRow.run_id.in_(run_ids), TraceRow.kind == "agent"
            )
            return {str(run): json.loads(text) for run, text in session.execute(query.order_by(TraceRow.seq))}

    def run_by_key(self, company_id: str, key: str) -> RunState | None:
        with self.sessions() as session:
            row = session.scalars(
                select(RunRow).where(RunRow.company_id == company_id, RunRow.idempotency_key == key)
            ).first()
            return RunState.model_validate_json(row.payload) if row else None

    def done(self, key: str) -> dict[str, Any] | None:
        with self.sessions() as session:
            row = session.get(DoneTask, key)
            return json.loads(row.summary) if row else None

    def finish_task(self, key: str, run_id: str, records: list[Record], summary: dict[str, Any]) -> None:
        """Save records and the done mark in one transaction."""
        with self.sessions.begin() as session:
            self._insert(records, session)
            session.merge(
                DoneTask(key=key, run_id=run_id, status=summary["status"], summary=json.dumps(summary, default=str))
            )

    def trace(self, **values: Any) -> int:
        values["payload"] = json.dumps(values.get("payload", {}), default=str, ensure_ascii=False)
        with self.sessions.begin() as session:
            row = TraceRow(created_at=utc_now().isoformat(), **values)
            session.add(row)
            session.flush()
            return row.seq

    def traces(self, run_id: str | None, after: int = 0, kinds: Sequence[str] = ()) -> list[dict[str, Any]]:
        with self.sessions() as session:
            query = select(TraceRow).where(TraceRow.run_id == run_id, TraceRow.seq > after).order_by(TraceRow.seq)
            if kinds:
                query = query.where(TraceRow.kind.in_(kinds))
            return [
                {
                    "seq": r.seq,
                    "kind": r.kind,
                    "step": r.step,
                    "agent_id": r.agent_id,
                    "status": r.status,
                    "seconds": r.seconds,
                    "tokens": r.tokens,
                    "input_hash": r.input_hash,
                    "payload": json.loads(r.payload),
                    "created_at": r.created_at,
                }
                for r in session.scalars(query)
            ]

    def count_up(self, key: str, amount: float = 1.0) -> float:
        with self.sessions.begin() as session:
            row = session.get(CounterRow, key)
            if row is None:
                row = CounterRow(key=key, amount=0.0)
                session.add(row)
            row.amount += amount
            return row.amount

    def counter(self, key: str) -> float:
        with self.sessions() as session:
            row = session.get(CounterRow, key)
            return row.amount if row else 0.0

    def count(self, table: Table) -> int:
        with self.sessions() as session:
            return session.scalar(select(func.count()).select_from(table)) or 0
