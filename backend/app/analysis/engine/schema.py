"""Engine-side observation schema and panel builder."""

from __future__ import annotations

from datetime import datetime
from enum import IntEnum
from typing import Literal, Optional

import pandas as pd
from pydantic import BaseModel, Field


class SourceTier(IntEnum):
    STRUCTURED = 1  # XBRL, Prowess, Capitaline
    SEMI_STRUCTURED = 2  # annual-report PDFs, MCA filings, IO tables
    OPEN_WEB = 3  # news, company sites; never a frontier input alone


class ProvenanceRecord(BaseModel):
    source_tier: SourceTier
    source_ref: str = Field(..., description="URL, database name + query, or filing ID")
    locator: Optional[str] = Field(None, description="Page number, table name or XBRL tag")
    extraction_method: Literal["api", "database_export", "pdf_table", "manual"]
    extracted_at: datetime
    confidence: float = Field(..., ge=0.0, le=1.0)


class Observation(BaseModel):
    firm_id: str
    fiscal_year: str = Field(..., description="Fiscal label, e.g. 'FY2024 (Apr 2023-Mar 2024)'")
    variable: str
    value: float
    unit: str = Field(..., description="e.g. 'INR crore'")
    currency: Optional[str] = None
    constant_prices_base: Optional[str] = Field(None, description="Base year if deflated")
    provenance: ProvenanceRecord


def build_panel(
    observations: list[Observation],
    inputs: list[str],
    outputs: list[str],
    min_confidence: float = 0.0,
    max_tier: SourceTier = SourceTier.SEMI_STRUCTURED,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Pivot observations to one row per firm-year; return (panel, dropped)."""
    rows = [
        {
            "firm_id": o.firm_id,
            "fiscal_year": o.fiscal_year,
            "variable": o.variable,
            "value": o.value,
            "unit": o.unit,
        }
        for o in observations
        if o.provenance.confidence >= min_confidence and o.provenance.source_tier <= max_tier
    ]
    if not rows:
        raise ValueError("No observations passed the confidence and tier filters.")
    long = pd.DataFrame(rows)

    units = long.groupby("variable")["unit"].nunique()
    mixed = units[units > 1]
    if not mixed.empty:
        raise ValueError(f"Mixed units for variables {list(mixed.index)}; normalise before building the panel.")

    wide = long.pivot_table(index=["firm_id", "fiscal_year"], columns="variable", values="value", aggfunc="first")
    needed = inputs + outputs
    for col in needed:
        if col not in wide.columns:
            wide[col] = float("nan")
    missing_mask = wide[needed].isna()
    dropped = pd.DataFrame({"missing": missing_mask.apply(lambda r: [c for c in needed if r[c]], axis=1)})
    dropped = dropped[dropped["missing"].map(len) > 0]
    panel = wide.loc[~missing_mask.any(axis=1), needed].copy()
    return panel, dropped
