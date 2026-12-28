from __future__ import annotations

from collections import defaultdict

from app.assurance.accepted import CHECKERS
from app.contracts import Claim, ControlNote, Paragraph, Record, Result, Task, Verdict
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def reasons(claims: list[Claim], verdicts: list[Verdict]) -> dict[str, str]:
    """Why each failed claim goes back, by claim id."""
    out: dict[str, list[str]] = defaultdict(list)
    checked: dict[str, set[str]] = defaultdict(set)
    for v in verdicts:
        checked[v.claim_id].add(v.checker)
        if v.decision != "pass" and v.checker in CHECKERS:
            out[v.claim_id].append(v.reason)
    for claim in claims:
        if gone := CHECKERS - checked[claim.id]:
            out[claim.id].append(f"not checked by {sorted(gone)[0]}")
    return {c.id: "; ".join(out[c.id]) for c in claims if out[c.id]}


def may_retry(loop: int, cap: int) -> bool:
    return loop + 1 < cap


def must_drop(claim: Claim, verdicts: list[Verdict]) -> bool:
    return any(v.claim_id == claim.id and v.decision == "drop" for v in verdicts)


class RewriteLoopController(BaseAgent):
    manifest = manifest(
        "M22.5", "Rewrite Loop Controller", "worker", "Claim Verdict Paragraph", "ControlNote Verdict Paragraph"
    )
    sub_agents = {"Reason returned": reasons, "Three-round cap": may_retry, "Drop rule": must_drop}

    async def run(self, task: Task, ctx: Context) -> Result:
        verdicts = ctx.read(Verdict)
        if task.step == 12:
            return Result.of(self.settle(ctx.read(Paragraph), verdicts))
        claims = [c for c in ctx.read(Claim) if c.round == task.loop]
        failed = reasons(claims, verdicts)
        cap = ctx.config.get("recovery", "limits")["rewrites"]
        redo, dropped = {}, []
        for claim in [c for c in claims if c.id in failed]:
            if may_retry(task.loop, cap) and not must_drop(claim, verdicts):
                redo[claim.key] = failed[claim.id]
            else:
                dropped.append(claim)
        out: list[Record] = [
            Verdict(
                claim_id=c.id, claim_key=c.key, checker="M22.5", decision="drop", reason=failed[c.id], round=task.loop
            )
            for c in dropped
        ]
        values = {
            "again": bool(redo),
            "loop": task.loop,
            "redo": redo,
            "dropped": {c.key: failed[c.id] for c in dropped},
        }
        return Result.of([*out, ControlNote(agent_id="M22.5", topic="loop_b", values=values)])

    def settle(self, paragraphs: list[Paragraph], verdicts: list[Verdict]) -> list[Record]:
        """A draft becomes text of the report only when every checker passed it."""
        out: list[Record] = []
        for p in [p for p in paragraphs if p.status == "draft"]:
            mine = {v.checker: v.decision for v in verdicts if v.claim_id == p.id}
            good = mine.keys() >= CHECKERS and all(d == "pass" for d in mine.values())
            out.append(p.revise(status="checked" if good else "dropped"))
        return out
