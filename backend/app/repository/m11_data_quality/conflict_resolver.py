from __future__ import annotations

from collections import defaultdict

from app.contracts import Observation, QualityFlag, Record, Result, ReviewItem, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def by_tier(rows: list[Observation]) -> list[Observation]:
    """Only the most official tier that is present."""
    best = min(int(r.provenance.tier) for r in rows)
    return [r for r in rows if int(r.provenance.tier) == best]


def restated(rows: list[Observation], limit: float) -> tuple[Observation, bool]:
    """A later reprint replaces the first print; the flag says whether it changed."""
    first = [r for r in rows if not r.comparative]
    later = [r for r in rows if r.comparative]
    if not first or not later:
        return rows[-1], False
    changed = gap(first[-1], later[-1]) > limit
    return (later[-1], True) if changed else (first[-1], False)


def gap(a: Observation, b: Observation) -> float:
    top = max(abs(float(a.value)), abs(float(b.value)))
    return abs(float(a.value) - float(b.value)) / top if top else 0.0


def ask_human(rows: list[Observation], chosen: Observation) -> ReviewItem:
    values = [f"{r.value} ({r.provenance.source_ref})" for r in rows]
    return ReviewItem(
        kind="conflict",
        subject=f"{chosen.firm_id} {chosen.fiscal_year} {chosen.variable}",
        raised_by="M11.3",
        question=f"Sources disagree on {chosen.variable.replace('_', ' ')}: {'; '.join(values)}. Which is right?",
        payload={"used": chosen.id, "observations": [r.id for r in rows]},
    )


class ConflictResolver(BaseAgent):
    manifest = manifest(
        "M11.3",
        "Conflict Resolver",
        "worker",
        "Observation QualityFlag ReviewItem",
        "Observation QualityFlag ReviewItem",
    )
    sub_agents = {"Tier precedence": by_tier, "Restatement rule": restated, "Human queue": ask_human}

    async def run(self, task: Task, ctx: Context) -> Result:
        rows = [o for o in ctx.read(Observation) if o.stage in ("normalised", "resolved")]
        if not rows:
            return Result.missing("normalised observations")
        limit = ctx.config.load("analysis")["quality"]["conflict_gap"]
        order = ctx.config.load("variables")["basis_preference"]
        rejected = {f.observation_id for f in ctx.read(QualityFlag) if f.severity == "reject" and f.observation_id}
        asked = {r.subject for r in ctx.read(ReviewItem)}
        cells: dict[tuple[str, str, str], list[Observation]] = defaultdict(list)
        basis_of: dict[str, str] = {}
        for firm in {o.firm_id for o in rows}:
            counts: dict[str, int] = defaultdict(int)
            for o in rows:
                if o.firm_id == firm:
                    counts[o.basis] += 1
            basis_of[firm] = next(b for b in order if counts[b])
        for o in rows:
            if o.basis == basis_of[o.firm_id]:
                cells[(o.firm_id, o.fiscal_year, o.variable)].append(o)
        out: list[Record] = []
        for (firm, year, variable), found in sorted(cells.items()):
            clean = [o for o in found if o.id not in rejected] or found
            top = sorted(by_tier(clean), key=lambda o: (o.provenance.source_ref, str(o.created_at)))
            chosen, changed = restated(top, limit)
            same_kind = [o for o in top if o.comparative == chosen.comparative]
            if any(gap(o, chosen) > limit for o in same_kind):
                item = ask_human(same_kind, chosen)
                if item.subject not in asked:
                    out.append(item)
            if changed:
                out.append(
                    QualityFlag(
                        firm_id=firm,
                        fiscal_year=year,
                        variable=variable,
                        check="restated",
                        severity="info",
                        message=f"{variable.replace('_', ' ').capitalize()} was restated; the later value is used",
                        observation_id=chosen.id,
                    )
                )
            for o in found:
                if o.stage == "resolved" and o.id != chosen.id:
                    out.append(o.revise(stage="normalised"))
            if chosen.stage != "resolved":
                kept = chosen.id in rejected
                flags = [*chosen.flags, "failed identity check"] if kept else chosen.flags
                out.append(chosen.revise(stage="resolved", flags=flags))
        return Result.of(out)
