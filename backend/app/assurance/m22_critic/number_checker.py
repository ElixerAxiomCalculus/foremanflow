from __future__ import annotations

import re

from app.assurance.accepted import claim_verdict, paragraph_verdict
from app.assurance.claim_maker import template_fault
from app.contracts import Claim, PanelSnapshot, Paragraph, Peer, Record, Result, SlotRef, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.nlp.formatting import lookup, render
from app.nlp.slots import SLOT


def resolve(ref: SlotRef, records: dict[str, Record]) -> object:
    """Value the slot points to; raises when the reference is dead."""
    return lookup(records[ref.record_id], ref.path)


def value_matches(ref: SlotRef, value: object, unit: str) -> bool:
    return render(value, ref.format, unit) == ref.value


def loose_digits(text: str) -> bool:
    """Figures are allowed only inside slots."""
    return bool(re.search(r"\d", SLOT.sub("", text)))


def check_claim(claim: Claim, records: dict[str, Record], unit: str) -> str | None:
    """Reason to refuse the claim's numbers, or None."""
    if not claim.references:
        return "claim has no reference"
    if loose_digits(claim.text):
        return "figure outside a slot"
    used = {name for key, name in SLOT.findall(claim.text) if key == claim.key}
    if used != set(claim.slots):
        return "slots and text do not match"
    for name, ref in claim.slots.items():
        if ref.record_id not in records:
            return f"{name} points to a missing record"
        try:
            value = resolve(ref, records)
        except (KeyError, IndexError, ValueError):
            return f"{name} points to a missing field"
        if value is None or not value_matches(ref, value, unit):
            return f"{name} differs from the stored value"
    return None


def firm_fault(claim: Claim, records: dict[str, Record], firms: set[str]) -> str | None:
    """Every figure must belong to the firm the claim names."""
    named = records[claim.slots["firm"].record_id] if "firm" in claim.slots else None
    subject = getattr(named, "firm_id", None)
    if subject is None:
        return None
    for name, ref in claim.slots.items():
        record = records[ref.record_id]
        owners = {getattr(record, "firm_id", None)} - {None}
        parts = ref.path.split("/")
        owners |= {f for f in firms for p in parts if p == f or p.rsplit(" ", 1)[0] == f}
        try:
            row = lookup(record, "/".join(parts[:-1])) if len(parts) > 1 else None
        except (KeyError, IndexError, ValueError):
            row = None
        if isinstance(row, dict) and isinstance(row.get("firm"), str):
            owners.add(row["firm"])
        if owners - {subject}:
            return f"{name} belongs to another firm"
    return None


class NumberChecker(BaseAgent):
    manifest = manifest(
        "M22.1",
        "Number Checker",
        "worker",
        "Claim Verdict Paragraph PanelSnapshot AnalysisResult Fact Peer TechObservation CoverageReport",
        "Verdict",
    )
    sub_agents = {"Reference resolver": resolve, "Value match": value_matches, "Rounding rule": render}

    async def run(self, task: Task, ctx: Context) -> Result:
        claims = ctx.read(Claim)
        if not claims:
            return Result.missing("claims")
        snapshot = ctx.latest(PanelSnapshot)
        unit = snapshot.unit if snapshot else ctx.config.get("variables", "canonical_unit")
        wanted = {ref.record_id for c in claims for ref in c.slots.values()}
        records = {i: r for i in sorted(wanted) if (r := ctx.resolve(i))}
        templates = ctx.config.load("templates/claims")["templates"]
        firms = {p.firm_id for p in ctx.read(Peer)}
        out: list[Record] = []
        for claim in [c for c in claims if c.round == task.loop or task.step == 12]:
            reason = (
                check_claim(claim, records, unit)
                or template_fault(claim, templates, records)
                or firm_fault(claim, records, firms)
            )
            out.append(claim_verdict(claim, "M22.1", reason, task.loop))
        for paragraph in [p for p in ctx.read(Paragraph) if p.status == "draft"]:
            bad = any(loose_digits(s.text) for s in paragraph.sentences)
            out.append(paragraph_verdict(paragraph, "M22.1", "figure outside a slot" if bad else None))
        return Result.of(out)
