"""Filers move to newer tags, so a variable needs its replacements too; all figures are synthetic."""

from datetime import UTC, datetime

import pytest

from app.contracts import RawDocument
from app.core.config import read_yaml
from app.core.settings import BACKEND_ROOT
from app.domain.m12_finance.structured_reader import read_facts

NEWER = {
    "net_fixed_assets": (
        "PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAssetAfterAccumulatedDepreciationAndAmortization"
    ),
    "finance_cost": "InterestExpenseNonoperating",
    "capital_expenditure": "PaymentsToAcquireProductiveAssets",
    "profit_before_tax": "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
}
OLDER = {"net_fixed_assets": "PropertyPlantAndEquipmentNet", "finance_cost": "InterestExpense"}


def entry(year, value):
    dates = {"start": f"{year}-01-01", "end": f"{year}-12-31", "filed": f"{year + 1}-02-15"}
    return {**dates, "val": value, "form": "10-K", "accn": f"synthetic-{year}"}


def read(tags):
    table = read_yaml(BACKEND_ROOT / "config" / "variables.yaml")
    book = {tag: {"units": {"USD": rows}} for tag, rows in tags.items()}
    now = datetime.now(UTC)
    file = RawDocument(firm_id="alpha", origin="test", fetched_at=now, sha256="0" * 64, size=1, mime="application/json")
    rows = read_facts({"facts": {"us-gaap": book}}, file, table["variables"], table["xbrl"])
    return {(o.variable, o.fiscal_year): int(o.value) for o in rows}


@pytest.mark.parametrize("variable", NEWER)
def test_newer_tag_is_read(variable):
    assert read({NEWER[variable]: [entry(2025, 135)]}) == {(variable, "FY2025"): 135}


@pytest.mark.parametrize("variable", OLDER)
def test_change_of_tag_keeps_every_year_and_the_first_tag_wins(variable):
    got = read({OLDER[variable]: [entry(2023, 1), entry(2024, 2)], NEWER[variable]: [entry(2024, 9), entry(2025, 3)]})
    assert got == {(variable, "FY2023"): 1, (variable, "FY2024"): 2, (variable, "FY2025"): 3}
