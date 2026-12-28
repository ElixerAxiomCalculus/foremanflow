from __future__ import annotations

from collections.abc import Mapping
from fnmatch import fnmatchcase
from string import Formatter
from typing import Any

from app.contracts import AnalysisResult, Claim, ControlNote, Record, SlotRef
from app.nlp.formatting import slot
from app.nlp.slots import SLOT

Source = tuple[Record, str]
LOWER: dict[str, Any] = {"high": "medium", "medium": "low", "low": "low"}


def source_name(record: Record) -> str:
    return record.topic if isinstance(record, AnalysisResult) else record.record_type


def full_path(record: Record, path: str) -> str:
    """Result paths are written without the leading field name."""
    if isinstance(record, AnalysisResult) and not path.startswith(("intervals/", "warnings/")):
        return f"values/{path}"
    return path


def short_path(record: Record, path: str) -> str:
    return path.removeprefix("values/") if isinstance(record, AnalysisResult) else path


def template_fault(claim: Claim, templates: Mapping[str, Any], records: Mapping[str, Record]) -> str | None:
    """Reason why a claim does not follow its template, or None."""
    spec = templates.get(claim.template_id)
    if spec is None:
        return "unknown template"
    if claim.claim_type != spec["type"] or claim.section != spec["section"]:
        return "claim type or section differs from its template"
    if claim.text != bind(spec["text"], claim.key):
        return "text differs from its template"
    if set(claim.slots) != set(spec["slots"]):
        return "slots differ from the template"
    for name, (style, source, pattern) in spec["slots"].items():
        ref = claim.slots[name]
        if ref.format != style:
            return f"wrong unit: {name} is written as {ref.format}, not {style}"
        record = records.get(ref.record_id)
        if record is None:
            return f"{name} points to a missing record"
        if source not in ("*", source_name(record)) or not fnmatchcase(short_path(record, ref.path), pattern):
            return f"{name} points to the wrong figure"
    return None


def bind(text: str, key: str) -> str:
    """Put the claim's key in front of every slot name."""
    out = text
    for name in slot_names(text):
        out = out.replace("{" + name + "}", "{" + f"{key}.{name}" + "}")
    return out


def slot_names(text: str) -> list[str]:
    return [f for _, f, _, _ in Formatter().parse(text) if f]


def redo_reasons(notes: list[ControlNote], loop: int) -> dict[str, str]:
    """Claims the critic sent back in the last round."""
    found = [n.values for n in notes if n.topic == "loop_b" and n.values.get("loop") == loop - 1]
    return dict(found[-1].get("redo", {})) if found else {}


class ClaimMaker:
    """Fills templates; keys stay the same in every rewrite round."""

    def __init__(self, table: Mapping[str, Any], first: int, unit: str, loop: int, redo: Mapping[str, str]) -> None:
        self.templates = table["templates"]
        self.next, self.unit, self.loop, self.redo = first, unit, loop, redo
        self.claims: list[Claim] = []

    def add(
        self,
        template: str,
        slots: Mapping[str, Source],
        references: list[Record],
        certainty: Any = "medium",
        stake: float = 0.0,
        quotes: list[str] | None = None,
    ) -> str:
        key, spec = f"c{self.next}", self.templates[template]
        self.next += 1
        if self.loop and key not in self.redo:
            return key
        if self.loop and "certainty" in self.redo[key]:
            certainty = LOWER[certainty]
        filled: dict[str, SlotRef] = {
            name: slot(record, full_path(record, path), spec["slots"][name][0], self.unit)
            for name, (record, path) in slots.items()
        }
        ids = [r.id for r in references] + [r.id for r, _ in slots.values()]
        self.claims.append(
            Claim(
                key=key,
                claim_type=spec["type"],
                section=spec["section"],
                template_id=template,
                text=bind(spec["text"], key),
                slots=filled,
                references=list(dict.fromkeys(ids)),
                quotes=quotes or [],
                certainty=certainty,
                value_at_stake=float(stake),
                round=self.loop,
            )
        )
        return key


def outside(text: str) -> str:
    return SLOT.sub(" ", text)
