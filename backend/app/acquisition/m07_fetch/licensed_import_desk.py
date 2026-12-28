from __future__ import annotations

import io
import re
from decimal import Decimal
from typing import Any
from zipfile import BadZipFile

import pandas as pd
from rapidfuzz import fuzz, process

from app.contracts import (
    Firm,
    Observation,
    Problem,
    Provenance,
    RawDocument,
    Record,
    Result,
    SourceTier,
    Task,
)
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.ids import slug
from app.nlp.quantities import parse_number, split_unit, unit_in_header
from app.repository.vault import read_raw

PANEL_TYPES = {"panel_template", "prowess", "capitaline"}


def load_table(data: bytes, mime: str) -> pd.DataFrame:
    if "csv" in mime or "text" in mime:
        return pd.read_csv(io.BytesIO(data), dtype=str, keep_default_na=False, encoding="utf-8-sig")
    return pd.read_excel(io.BytesIO(data), dtype=str).fillna("")


def fiscal_label(text: str) -> str | None:
    """Any common year spelling to a label such as FY2025."""
    raw = text.strip()
    if m := re.fullmatch(r"(?:FY\s*)?(20\d\d)\s*[-/]\s*(\d{2}|\d{4})", raw, re.IGNORECASE):
        return f"FY{m[1][:2]}{m[2][-2:]}"
    if m := re.fullmatch(r"FY\s*(\d{2})", raw, re.IGNORECASE):
        return f"FY20{m[1]}"
    if m := re.search(r"(20\d\d)", raw):
        return f"FY{m[1]}"
    return None


def _wide(frame: pd.DataFrame, spec: dict[str, Any], variables: dict[str, Any]) -> tuple[pd.DataFrame, list[Problem]]:
    """Turn a vendor export with one column per item into long rows."""

    def find(options: list[str]) -> str | None:
        hit = process.extractOne(options[0], frame.columns, scorer=fuzz.token_sort_ratio)
        exact = [c for c in frame.columns for o in options if c.strip().lower() == o.lower()]
        return exact[0] if exact else (hit[0] if hit and hit[1] >= 90 else None)

    firm, year = find(spec["firm"]), find(spec["year"])
    if firm is None or year is None:
        return pd.DataFrame(), [Problem(code="columns", message="Firm or year column not found")]
    parts = []
    for name, item in variables.items():
        choices = [*item["synonyms"], item["label"]]
        for column in frame.columns:
            plain = re.sub(r"\(.*?\)", "", column).strip().lower()
            if plain in {c.lower() for c in choices}:
                unit = unit_in_header(column) or ""
                part = pd.DataFrame({"firm": frame[firm], "fiscal_year": frame[year], "value": frame[column]})
                parts.append(
                    part.assign(variable=name, unit=unit, basis="unknown", source_file="export", page="", note=column)
                )
                break
    if not parts:
        return pd.DataFrame(), [Problem(code="columns", message="No known line items in the export")]
    return pd.concat(parts, ignore_index=True), []


def read_prowess(frame: pd.DataFrame, table: dict[str, Any], variables: dict[str, Any]) -> Any:
    return _wide(frame, table["prowess"], variables)


def read_capitaline(frame: pd.DataFrame, table: dict[str, Any], variables: dict[str, Any]) -> Any:
    return _wide(frame, table["capitaline"], variables)


def read_manual(frame: pd.DataFrame, table: dict[str, Any], variables: dict[str, Any]) -> Any:
    """The hand-built panel template."""
    columns = table["panel_template"]["columns"]
    missing = [c for c in columns.values() if c not in frame.columns]
    if missing:
        return pd.DataFrame(), [Problem(code="columns", message=f"Missing columns {missing}")]
    return frame.rename(columns={v: k for k, v in columns.items()}), []


READERS = {"panel_template": read_manual, "prowess": read_prowess, "capitaline": read_capitaline}


def to_records(
    frame: pd.DataFrame, document: RawDocument, variables: dict[str, Any], licence: str
) -> tuple[list[Record], list[Problem]]:
    """Checked rows as observations; a bad row is reported, not repaired."""
    out: list[Record] = []
    problems: list[Problem] = []
    manual = document.doc_type == "panel_template"
    for number, row in enumerate(frame.to_dict("records"), start=2):
        value, year = parse_number(str(row["value"])), fiscal_label(str(row["fiscal_year"]))
        issues = []
        if not str(row["firm"]).strip():
            issues.append("no firm")
        if row["variable"] not in variables:
            issues.append(f"unknown variable {row['variable']!r}")
        if value is None:
            issues.append("no number")
        if year is None:
            issues.append("no fiscal year")
        try:
            split_unit(str(row["unit"]))
        except ValueError as error:
            issues.append(str(error))
        if manual and not (str(row["source_file"]).strip() and str(row["page"]).strip()):
            issues.append("no source file or page")
        if issues:
            problems.append(Problem(code="bad_row", message="; ".join(issues), subject=f"row {number}"))
            continue
        name = str(row["firm"]).strip()
        source = Provenance(
            tier=SourceTier.DOCUMENT if manual else SourceTier.STRUCTURED,
            source_ref=str(row["source_file"]),
            locator=f"p. {row['page']}" if row["page"] else str(row["note"]),
            method="manual" if manual else "database_export",
            confidence=1.0 if manual else 0.95,
            licence=licence,
            document_id=document.id,
            quote=str(row["value"]),
        )
        basis: Any = row["basis"] if row["basis"] in ("standalone", "consolidated") else "unknown"
        unit = str(row["unit"])
        out.append(
            Observation(
                firm_id=slug(name),
                fiscal_year=str(year),
                variable=str(row["variable"]),
                value=value or Decimal(0),
                unit=unit,
                currency=split_unit(unit)[0],
                basis=basis,
                stage="verified",
                provenance=source,
            )
        )
    names = {slug(str(r)): str(r).strip() for r in frame["firm"] if str(r).strip()}
    firms = [Firm(firm_id=k, name=v, source_ref=document.origin) for k, v in sorted(names.items())]
    return [*firms, *out], problems


class LicensedImportDesk(BaseAgent):
    manifest = manifest("M07.4", "Licensed Import Desk", "worker", "RawDocument Observation", "Observation Firm")
    sub_agents = {
        "Prowess export": read_prowess,
        "Capitaline export": read_capitaline,
        "Manual file drop": read_manual,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        wanted = task.params.get("document_id")
        files = [d for d in ctx.read(RawDocument) if d.doc_type in PANEL_TYPES and wanted in (None, d.id)]
        if not files:
            return Result.missing("panel export")
        seen = {o.provenance.document_id for o in ctx.read(Observation, history=True)} if wanted is None else set()
        table, variables = ctx.config.load("imports"), ctx.config.load("variables")["variables"]
        out: list[Record] = []
        problems: list[Problem] = []
        for file in [f for f in files if f.id not in seen]:
            try:
                frame = load_table(read_raw(ctx.settings, file.sha256), file.mime)
            except (ValueError, BadZipFile, KeyError, OSError) as error:
                problems.append(Problem(code="unreadable", message=f"The table cannot be read: {error}"[:300]))
                continue
            long, found = READERS[file.doc_type](frame, table, variables)
            problems += found
            if long.empty:
                continue
            licence = table[file.doc_type].get("licence", "hand-built from published reports")
            records, bad = to_records(long, file, variables, licence)
            out += records
            problems += bad
        return Result.of(out, problems)
