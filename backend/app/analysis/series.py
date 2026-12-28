from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass, field

from app.contracts import RawDocument
from app.core.settings import Settings
from app.nlp.periods import year_number
from app.repository.vault import read_raw


@dataclass
class Series:
    """Calendar-year values of one published series."""

    code: str
    document_id: str
    published: str
    values: dict[int, float] = field(default_factory=dict)

    def fiscal(self, label: str, base_month: int = 3) -> float | None:
        """Average over a fiscal year, weighted by the months in each calendar year."""
        year = year_number(label)
        late = self.values.get(year)
        early = self.values.get(year - 1)
        if base_month == 12:
            return late
        if early is None:
            return None
        share = base_month / 12
        return early if late is None else share * late + (1 - share) * early


def read_series(settings: Settings, files: Iterable[RawDocument], code: str) -> Series | None:
    """Newest stored World Bank file of this series."""
    found = None
    for file in sorted((f for f in files if f.doc_type == "price_series"), key=lambda f: f.fetched_at):
        try:
            head, rows = json.loads(read_raw(settings, file.sha256))
        except (ValueError, TypeError):
            continue
        values = {int(r["date"]): float(r["value"]) for r in rows or [] if r["value"] and r["indicator"]["id"] == code}
        if values:
            found = Series(code, file.id, str(head.get("lastupdated", "")), values)
    return found
