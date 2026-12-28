from __future__ import annotations

import json
import re
from datetime import date
from decimal import Decimal
from typing import Any

from app.contracts import Observation, Problem, Provenance, RawDocument, Record, Result, SourceTier, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.nlp.periods import label_of
from app.repository.vault import read_raw


def tag_map(variables: dict[str, Any]) -> dict[str, list[str]]:
    """XBRL tags of each variable, best first."""
    return {name: item["xbrl"] for name, item in variables.items() if item.get("xbrl")}


def field_map(columns: list[str], variables: dict[str, Any]) -> dict[str, str]:
    """Database column to variable; unknown columns are left out."""
    names = {n.lower(): v for v, item in variables.items() for n in [*item["synonyms"], item["label"]]}
    plain = {c: re.sub(r"\(.*?\)", "", c).strip().lower() for c in columns}
    return {c: names[p] for c, p in plain.items() if p in names}


def annual_facts(facts: list[dict[str, Any]], rules: dict[str, Any]) -> list[tuple[dict[str, Any], bool]]:
    """First and latest annual report of each year end; the second is a comparative."""
    low, high = rules["year_days"]
    by_end: dict[str, list[dict[str, Any]]] = {}
    for fact in facts:
        if fact.get("form") not in rules["annual_forms"]:
            continue
        if "start" in fact:
            days = (date.fromisoformat(fact["end"]) - date.fromisoformat(fact["start"])).days + 1
            if not low <= days <= high:
                continue
        by_end.setdefault(fact["end"], []).append(fact)
    out = []
    for end in sorted(by_end):
        filed = sorted(by_end[end], key=lambda f: (f["filed"], f["accn"]))
        out.append((filed[0], False))
        if filed[-1]["accn"] != filed[0]["accn"]:
            out.append((filed[-1], True))
    return out


def read_facts(
    data: dict[str, Any], file: RawDocument, variables: dict[str, Any], rules: dict[str, Any]
) -> list[Record]:
    books = data.get("facts", {})
    out: list[Record] = []
    for variable, tags in tag_map(variables).items():
        seen: set[tuple[str, bool]] = set()
        for tag in tags:
            for book in ("us-gaap", "ifrs-full"):
                for unit, facts in books.get(book, {}).get(tag, {}).get("units", {}).items():
                    if not re.fullmatch(r"[A-Z]{3}", unit):
                        continue
                    for fact, later in annual_facts(facts, rules):
                        if (fact["end"], later) in seen:
                            continue
                        seen.add((fact["end"], later))
                        out.append(observation(variable, f"{book}:{tag}", unit, fact, later, file))
    return out


def observation(
    variable: str, tag: str, unit: str, fact: dict[str, Any], later: bool, file: RawDocument
) -> Observation:
    end = date.fromisoformat(fact["end"])
    return Observation(
        firm_id=file.firm_id or "",
        fiscal_year=label_of(end),
        variable=variable,
        value=Decimal(str(fact["val"])),
        unit=unit,
        currency=unit,
        basis="consolidated",
        comparative=later,
        flags=[] if end.month == 3 else [f"ends:{end.isoformat()}"],
        provenance=Provenance(
            tier=SourceTier.STRUCTURED,
            source_ref=f"{fact['form']} {fact['accn']}",
            locator=f"{tag} {fact['end']}",
            method="api",
            confidence=1.0,
            licence=file.licence,
            document_id=file.id,
            quote=str(fact["val"]),
        ),
    )


class StructuredReader(BaseAgent):
    manifest = manifest("M12.1", "Structured Reader", "worker", "RawDocument Observation", "Observation")
    sub_agents = {"XBRL tag map": tag_map, "Database field map": field_map, "Period selector": annual_facts}

    async def run(self, task: Task, ctx: Context) -> Result:
        table = ctx.config.load("variables")
        done = {o.provenance.document_id for o in ctx.read(Observation, history=True)}
        out: list[Record] = []
        problems = []
        for file in [f for f in ctx.read(RawDocument) if f.doc_type == "xbrl_facts" and f.id not in done]:
            data = json.loads(read_raw(ctx.settings, file.sha256))
            rows = read_facts(data, file, table["variables"], table["xbrl"])
            if not rows:
                problems.append(Problem(code="no_facts", message="No annual facts found", subject=file.firm_id))
            out += rows
        return Result.of(out, problems)
