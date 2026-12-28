from __future__ import annotations

import re
from typing import Any

from app.contracts import DocumentLabel, Fact, ParsedDocument, RawDocument, Record, Result, Table, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.nlp.quantities import convert_unit, parse_number
from app.nlp.text import short_quote

UNIT = re.compile(r"[\[(]?\b(mm|cm|in|inch|kN|N|lbf|kg|g|lb|rpm|r/min)\b[\])]?")


def is_datasheet_table(table: Table) -> bool:
    return len(table.rows) >= 2 and len(table.rows[0]) >= 2


def parameter_columns(table: Table, parameters: dict[str, Any]) -> dict[int, tuple[str, str]]:
    """Column to parameter and printed unit."""
    out: dict[int, tuple[str, str]] = {}
    for i, cell in enumerate(table.rows[0]):
        name = re.sub(r"[\[(].*?[\])]", "", cell.text).strip()
        for key, spec in parameters.items():
            hit = any(name == n if len(n) <= 2 else name.lower().startswith(n) for n in spec["names"])
            if hit and key not in {k for k, _ in out.values()}:
                unit = UNIT.search(cell.text)
                out[i] = (key, unit[1] if unit else spec["unit"])
                break
    return out


def normal_unit(value: float, unit: str, target: str) -> float:
    plain = {"r/min": "rpm", "in": "inch"}.get(unit, unit)
    return value if plain == target else round(convert_unit(value, plain, target), 6)


class ProductSpecificationAgent(BaseAgent):
    manifest = manifest(
        "M14.4", "Product Specification Agent", "worker", "ParsedDocument DocumentLabel RawDocument Fact", "Fact"
    )
    sub_agents = {
        "Datasheet reader": is_datasheet_table,
        "Parameter table": parameter_columns,
        "Unit normaliser": normal_unit,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        sheets = {d.document_id for d in ctx.read(DocumentLabel) if d.doc_type == "datasheet"}
        docs = [d for d in ctx.read(ParsedDocument) if d.document_id in sheets]
        if not docs:
            return Result.missing("datasheets")
        parameters = ctx.config.load("rules/technology")["parameters"]
        files = {f.id: f for f in ctx.read(RawDocument)}
        done = {f.document_id for f in ctx.read(Fact) if f.topic == "specification"}
        out: list[Record] = []
        for doc in [d for d in docs if d.document_id not in done]:
            file = files[doc.document_id]
            for table in [t for t in doc.tables if is_datasheet_table(t)]:
                columns = parameter_columns(table, parameters)
                if len(columns) < 2:
                    continue
                for row in table.rows[1:]:
                    values = {}
                    for i, (key, unit) in columns.items():
                        number = parse_number(row[i].text) if i < len(row) else None
                        if number is not None:
                            values[key] = {
                                "value": normal_unit(float(number), unit, parameters[key]["unit"]),
                                "unit": parameters[key]["unit"],
                            }
                    if len(values) < 2:
                        continue
                    name = row[0].text or "product"
                    out.append(
                        Fact(
                            firm_id=doc.firm_id,
                            subject=name,
                            topic="specification",
                            statement=f"Printed parameters of {name}",
                            quote=short_quote(" ".join(c.text for c in row if c.text)),
                            document_id=doc.document_id,
                            tier=file.tier,
                            company_id=doc.company_id,
                            source_ref=f"{file.title or file.origin}, p. {table.page}",
                            values=values,
                        )
                    )
        return Result.of(out)
