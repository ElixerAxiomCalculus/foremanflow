from __future__ import annotations

import io
import re
from typing import Any

import numpy as np
import pandas as pd
from rapidfuzz import fuzz
from scipy.optimize import linear_sum_assignment

from app.contracts import ControlNote, Problem, RawDocument, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.nlp.quantities import parse_number, unit_in_header
from app.repository.vault import read_raw

MATCH_FLOOR = 0.72


def read_sheets(data: bytes, mime: str) -> list[pd.DataFrame]:
    """Every sheet as text cells, without guessing a header row."""
    if "csv" in mime or "text" in mime:
        return [pd.read_csv(io.BytesIO(data), header=None, dtype=str, keep_default_na=False)]
    book = pd.read_excel(io.BytesIO(data), sheet_name=None, header=None, dtype=str)
    return [sheet.fillna("") for sheet in book.values()]


def map_labels(labels: list[str], variables: dict[str, Any]) -> dict[int, tuple[str, float]]:
    """Best one-to-one match of row labels to known line items."""
    names = list(variables)
    score = np.zeros((len(labels), len(names)))
    for i, label in enumerate(labels):
        for j, name in enumerate(names):
            choices = [*variables[name]["synonyms"], variables[name]["label"]]
            score[i, j] = max(fuzz.token_sort_ratio(label.lower(), c.lower()) for c in choices) / 100
    rows, cols = linear_sum_assignment(-score)
    return {
        int(i): (names[j], float(score[i, j])) for i, j in zip(rows, cols, strict=True) if score[i, j] >= MATCH_FLOOR
    }


def propose_fields(sheet: pd.DataFrame, variables: dict[str, Any], unit: str) -> list[dict[str, Any]]:
    """Figures found in one sheet, for the founder to confirm."""
    text = " ".join(map(str, sheet.to_numpy().ravel()[:200]))
    found_unit = unit_in_header(text) or unit
    years: dict[int, str] = {}
    for _, row in sheet.head(15).iterrows():
        for column, cell in enumerate(row):
            if match := re.search(r"(?:FY\s*)?(20\d\d)(?:\s*[-/]\s*(\d{2,4}))?", str(cell)):
                year = match[1] if not match[2] else match[1][:2] + match[2][-2:]
                years.setdefault(column, f"FY{year}")
    labels = [str(v) for v in sheet.iloc[:, 0]]
    out = []
    for index, (name, score) in map_labels(labels, variables).items():
        for column, period in years.items():
            value = parse_number(str(sheet.iat[index, column])) if column else None
            if value is not None:
                out.append(
                    {
                        "field_id": name,
                        "value": str(value),
                        "unit": found_unit,
                        "period": period,
                        "row_label": labels[index],
                        "score": round(score, 3),
                        "needs_confirmation": True,
                    }
                )
    return out


class StatementImporter(BaseAgent):
    manifest = manifest("M03.2", "Statement Importer", "worker", "RawDocument CompanyProfile", "ControlNote")
    sub_agents = {"Sheet reader": read_sheets, "Column mapper": map_labels, "Field confirmer": propose_fields}

    async def run(self, task: Task, ctx: Context) -> Result:
        files = [d for d in ctx.read(RawDocument) if d.doc_type == "company_statement"]
        if not files:
            return Result.missing("company statement file")
        table = ctx.config.load("variables")
        out: list[Record] = []
        problems = []
        for file in files:
            data = read_raw(ctx.settings, file.sha256)
            try:
                sheets = read_sheets(data, file.mime)
            except (ValueError, KeyError):
                note = "A statement can only be read from an XLSX or CSV file"
                problems.append(Problem(code="unreadable", message=note, subject=file.origin))
                continue
            proposed = [p for s in sheets for p in propose_fields(s, table["variables"], table["canonical_unit"])]
            if not proposed:
                problems.append(Problem(code="nothing_matched", message="No known line items", subject=file.origin))
            out.append(
                ControlNote(agent_id="M03.2", topic="statement", values={"document": file.id, "proposed": proposed})
            )
        return Result.of(out, problems)
