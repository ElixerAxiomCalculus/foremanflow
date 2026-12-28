"""Matching, parsing and reconciliation of statement figures."""

from datetime import date
from decimal import Decimal

import numpy as np
import pytest

from app.analysis.reconcile import covariance, reconcile
from app.analysis.series import Series
from app.contracts import Cell, Page, Table
from app.domain.m12_finance.span_verifier import number_in_quote, quote_on_page, unit_printed
from app.nlp.periods import aligned_year, period_end
from app.nlp.statements import read_table, table_from_text
from app.nlp.thresholds import Band
from app.repository.m11_data_quality.normaliser import price_factor

WEIGHTS = {"text": 0.6, "meaning": 0.25, "order": 0.15}
CUT = Band(0.72, 0.5)


def grid(*rows):
    return Table(page=1, index=0, rows=[[Cell(text=c) for c in r] for r in rows])


def read(services, table, text="(Rs. in crore)", statement="profit_and_loss"):
    variables = {k: v for k, v in services.config.load("variables")["variables"].items() if v["statement"] == statement}
    return read_table(table, Page(number=1, text=text), variables, WEIGHTS, CUT)


# Synthetic golden rows: printed label and the line it stands for.
LABELS = [
    ("I. Revenue from operations", "net_sales"),
    ("Revenue from operations (net)", "net_sales"),
    ("II Other income", "other_income"),
    ("(a) Cost of materials consumed", "materials_cost"),
    ("Raw materials consumed", "materials_cost"),
    ("Employee benefits expense", "employee_cost"),
    ("Employee benefit expenses", "employee_cost"),
    ("Finance costs", "finance_cost"),
    ("Depreciation and amortization expense", "depreciation"),
    ("Total Expenses", "total_expenses"),
    ("Profit before tax", "profit_before_tax"),
    ("Profit for the year", "net_profit"),
]


@pytest.mark.parametrize(("label", "expected"), LABELS)
def test_labels_are_recognised(services, label, expected):
    table = grid(
        ["Particulars", "2025", "2024"], [label, "10.5", "9.5"], ["Exceptional donation to a museum", "1.0", "2.0"]
    )
    readings, _, _ = read(services, table)
    assert {(r.variable, r.value) for r in readings if not r.comparative} == {(expected, Decimal("10.5"))}


def test_layout_traps(services):
    table = grid(
        ["Particulars", "Note No.", "Standalone", "", "Consolidated", ""],
        ["", "", "2024-25", "2023-24", "2024-25", "2023-24"],
        ["Revenue from operations", "24", "1,23,456.70", "98,765.40", "2,00,000.00", "1,50,000.00"],
        ["Changes in inventories of finished goods,", "", "", "", "", ""],
        ["work-in-progress and stock-in-trade", "28", "(12.50)", "–", "(20.00)", "3.10"],
    )
    readings, _, _ = read(services, table, "(₹ in lakhs)")
    got = {(r.variable, r.basis, r.end.year): r.value for r in readings}
    assert got[("net_sales", "standalone", 2025)] == Decimal("123456.70")
    assert got[("net_sales", "consolidated", 2024)] == Decimal("150000.00")
    assert got[("inventory_change", "standalone", 2025)] == Decimal("-12.50")
    assert ("inventory_change", "standalone", 2024) not in got
    assert {r.unit for r in readings} == {"INR lakh"}


def test_no_unit_and_no_match_are_reported(services):
    table = grid(["Particulars", "2025", "2024"], ["Revenue from operations", "1.0", "2.0"])
    readings, _, notes = read(services, table, "no scale here")
    assert not readings and "unit" in notes[0]
    assert read(services, grid(["x", "2025"], ["Number of employees", "120"]))[0] == []


def test_two_equal_rows_go_to_review(services):
    table = grid(
        ["", "2025", "2024"], ["Borrowings", "5.0", "4.0"], ["Inventories", "3.0", "2.0"], ["Borrowings", "7.0", "6.0"]
    )
    readings, weak, _ = read(services, table, statement="balance_sheet")
    assert "borrowings" not in {r.variable for r in readings} and [m.variable for m in weak] == ["borrowings"]


def test_text_reading_agrees_with_the_table():
    lines = [
        "Statement (Rs. in crore)",
        "Particulars Note March 31, 2025 March 31, 2024",
        "Revenue from operations 24 95.1 91.5",
        "Other income 25 0.95 0.92",
        "Total income 96.07 92.45",
    ]
    text = "\n".join(lines)
    table = table_from_text(Page(number=1, text=text))
    assert [c.text for c in table.rows[2]] == ["Revenue from operations", "95.1", "91.5"]


@pytest.mark.parametrize(
    ("text", "end"),
    [
        ("March 31, 2025", (2025, 3)),
        ("31.12.2024", (2024, 12)),
        ("2024-25", (2025, 3)),
        ("FY 2024", (2024, 3)),
        ("Year ended 31 December 2023", (2023, 12)),
        ("Dec 2022", (2022, 12)),
    ],
)
def test_period_end(text, end):
    found = period_end(text)
    assert (found.year, found.month) == end


@pytest.mark.parametrize(
    ("month", "label"), [(3, "FY2024"), (12, "FY2025"), (6, "FY2024"), (9, "FY2024"), (1, "FY2024")]
)
def test_fiscal_alignment(month, label):
    assert aligned_year(date(2024, month, 28)) == label


def test_price_factor_uses_months():
    series = Series("X", "d", "2026", {2022: 100.0, 2023: 110.0, 2024: 120.0})
    assert series.fiscal("FY2024") == pytest.approx(0.75 * 110 + 0.25 * 120)
    assert price_factor(series, "FY2023", "FY2024") == pytest.approx(112.5 / 102.5)


def test_span_rules():
    assert not quote_on_page("Net sales 7.54", "Net sales 17.54")
    assert quote_on_page("Net sales 1,234.50", "Net  sales\n1,234.50 1,100.00")
    assert number_in_quote(Decimal("-12.5"), "Loss (12.50)") and not number_in_quote(Decimal("12.4"), "Loss (12.50)")
    assert unit_printed("INR lakh", "(₹ in lakhs)") and not unit_printed("INR crore", "(₹ in lakhs)")


LINES = 11
ACCOUNTS = np.array(
    [
        [1, 1, -1, 0, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 0, 1, 1, 1, 1, -1, 0, 0, 0],
        [0, 0, 1, 0, 0, 0, 0, -1, -1, 0, 0],
        [0, 0, 0, 0, 0, 0, 0, 0, 1, -1, -1],
    ],
    float,
)


def statement(rng):
    sales, other = rng.uniform(50, 2000), rng.uniform(1, 30)
    costs = rng.dirichlet([20, 4, 1.5, 6]) * sales * rng.uniform(0.75, 1.02)
    profit = sales + other - costs.sum()
    tax = 0.25 * max(0, profit)
    return np.round([sales, other, sales + other, *costs, costs.sum(), profit, tax, profit - tax], 2)


def misread(rng, values, i):
    """A decimal slip, a wrong digit or a neighbouring value."""
    kind = rng.integers(3)
    if kind == 0:
        return round(values[i] * rng.choice([0.01, 0.1, 10, 100]), 2)
    if kind == 1:
        digits = list(f"{abs(values[i]):.2f}")
        place = rng.choice([p for p, c in enumerate(digits) if c.isdigit()])
        digits[place] = str((int(digits[place]) + rng.integers(1, 10)) % 10)
        return float("".join(digits)) * (np.sign(values[i]) or 1)
    return values[(i + rng.choice([-1, 1])) % LINES]


def test_reprinted_year_finds_and_locates_misreads():
    """Report section 5.12: one misread figure among 11 lines."""
    rng = np.random.default_rng(2026)
    eye, zero = np.eye(LINES), np.zeros_like(ACCOUNTS)
    A = np.block([[ACCOUNTS, zero], [zero, ACCOUNTS], [eye, -eye]])
    V = covariance(np.full(2 * LINES, 0.01), [(i, i + LINES) for i in range(LINES)])
    found = located = alarms = total = 0
    for _ in range(3000):
        true = statement(rng)
        i = int(rng.integers(LINES))
        wrong = misread(rng, true, i)
        alarms += reconcile(A, np.r_[true, true], V).failed
        if wrong == true[i]:
            continue
        x = np.r_[true, true]
        x[i] = wrong
        result = reconcile(A, x, V)
        total, found, located = total + 1, found + result.failed, located + (result.suspect == i)
    assert found / total >= 0.99 and located / total >= 0.99 and alarms == 0
