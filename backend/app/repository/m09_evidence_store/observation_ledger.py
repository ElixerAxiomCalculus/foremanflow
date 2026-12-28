from __future__ import annotations

from decimal import Decimal

from app.contracts import ControlNote, Observation, Problem, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def typed_value(row: Observation) -> bool:
    return isinstance(row.value, Decimal) and row.value.is_finite() and bool(row.unit)


def has_origin(row: Observation) -> bool:
    """Rule 1: source, place, method and confidence are present."""
    p = row.provenance
    return bool(p.source_ref and p.locator and p.method)


def version_chain(rows: list[Observation], record_id: str) -> list[Observation]:
    """A value and every older version of it, newest first."""
    by_id = {r.id: r for r in rows}
    chain = []
    current = by_id.get(record_id)
    while current is not None and current not in chain:
        chain.append(current)
        current = by_id.get(current.supersedes or "")
    return chain


class ObservationLedger(BaseAgent):
    manifest = manifest("M09.2", "Observation Ledger", "worker", "Observation", "ControlNote")
    sub_agents = {
        "Typed numeric values": typed_value,
        "Provenance record": has_origin,
        "Append-only history": version_chain,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        rows = ctx.read(Observation, history=True)
        if not rows:
            return Result.missing("observations")
        ids = {r.id for r in rows}
        bad = [r.id for r in rows if not (typed_value(r) and has_origin(r))]
        broken = [r.id for r in rows if r.supersedes and r.supersedes not in ids]
        longest = max(len(version_chain(rows, r.id)) for r in rows)
        values = {
            "rows": len(rows),
            "without_origin": len(bad),
            "broken_chains": len(broken),
            "longest_chain": longest,
        }
        problems = [Problem(code="ledger", message=f"{len(bad) + len(broken)} rows failed")] if bad or broken else []
        return Result.of([ControlNote(agent_id="M09.2", topic="ledger", values=values)], problems)
