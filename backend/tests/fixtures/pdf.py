"""A very small PDF writer for synthetic reports."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

Row = Sequence[str]


def width(text: str, size: float) -> float:
    return sum(0.278 if c in ",. ()" else 0.556 for c in text) * size


class Sheet:
    """One A4 page; y counts from the top."""

    def __init__(self) -> None:
        self.ops: list[str] = []
        self.y = 60.0

    def text(self, x: float, y: float, text: str, size: float = 9, bold: bool = False) -> None:
        safe = text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
        self.ops.append(f"BT /{'F2' if bold else 'F1'} {size} Tf {x:.1f} {842 - y:.1f} Td ({safe}) Tj ET")

    def title(self, text: str, size: float = 14) -> None:
        self.text(50, self.y, text, size, True)
        self.y += size + 10

    def line(self, text: str, size: float = 9) -> None:
        self.text(50, self.y, text, size)
        self.y += size + 5

    def rule(self, x0: float, y0: float, x1: float, y1: float) -> None:
        self.ops.append(f"0.5 w {x0:.1f} {842 - y0:.1f} m {x1:.1f} {842 - y1:.1f} l S")

    def table(self, rows: Sequence[Row], edges: Sequence[float], ruled: bool = True, height: float = 16) -> None:
        """First column left aligned, the others right aligned."""
        top = self.y
        for row in rows:
            for i, cell in enumerate(row):
                right = edges[i + 1] - 4
                self.text(edges[0] + 4 if i == 0 else right - width(cell, 9), self.y + 11, cell)
            self.y += height
        if ruled:
            for n in range(len(rows) + 1):
                self.rule(edges[0], top + n * height, edges[-1], top + n * height)
            for x in edges:
                self.rule(x, top, x, self.y)
        self.y += 14


def pdf(sheets: Sequence[Sheet]) -> bytes:
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b""]
    objects += [
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
    ]
    kids = []
    for sheet in sheets:
        body = "\n".join(sheet.ops).encode("cp1252", "replace")
        objects.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(body), body))
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents %d 0 R "
            b"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> >>" % len(objects)
        )
        kids.append(b"%d 0 R" % len(objects))
    objects[1] = b"<< /Type /Pages /Count %d /Kids [%s] >>" % (len(kids), b" ".join(kids))
    out = b"%PDF-1.4\n"
    offsets = []
    for n, item in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (n, item)
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    return out + b"trailer << /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objects) + 1, start)


def money(value: object, scale: int = 1) -> str:
    """Two decimals, negatives in brackets."""
    v = Decimal(str(value)) * scale
    return f"({abs(v):,.2f})" if v < 0 else f"{v:,.2f}"


PL = [
    ("Revenue from operations", "24", "net_sales"),
    ("Other income", "25", "other_income"),
    ("Total income", "", "total_income"),
    ("Cost of materials consumed", "26", "materials_cost"),
    ("Purchases of stock-in-trade", "27", "traded_goods"),
    ("Changes in inventories", "28", "inventory_change"),
    ("Employee benefits expense", "29", "employee_cost"),
    ("Finance costs", "30", "finance_cost"),
    ("Depreciation and amortisation expense", "3", "depreciation"),
    ("Other expenses", "31", "other_expenses"),
    ("Total expenses", "", "total_expenses"),
    ("Profit before tax", "", "profit_before_tax"),
    ("Tax expense", "32", "tax"),
    ("Profit for the year", "", "net_profit"),
]
BS = [
    ("Property, plant and equipment", "3", "net_fixed_assets"),
    ("Inventories", "8", "inventories"),
    ("Trade receivables", "9", "receivables"),
    ("Cash and cash equivalents", "10", "cash"),
    ("Total assets", "", "total_assets"),
    ("Total equity", "", "equity"),
    ("Borrowings", "15", "borrowings"),
    ("Trade payables", "18", "payables"),
]
NOTE = [
    ("Stores and spares consumed", "stores_spares"),
    ("Power and fuel", "power_fuel"),
    ("Freight and forwarding", "freight"),
    ("Repairs and maintenance", "repairs"),
]


STAFF = [
    ("Salaries, wages and bonus", "salaries_wages"),
    ("Contribution to provident and other funds", "provident_fund"),
    ("Staff welfare expenses", "staff_welfare"),
]


def annual_report(
    firm: str,
    now: dict[str, object],
    before: dict[str, object],
    *,
    ruled: bool = True,
    unit: str = "Rs. in crore",
    prose: Sequence[str] = (),
    basis: str = "Standalone",
    misprint: dict[str, str] | None = None,
) -> bytes:
    """Synthetic annual report with statements, a note and some prose."""
    year = int(str(now["fiscal_year"])[2:])
    edges = [50, 300, 340, 440, 545]
    shown = misprint or {}
    scale = 100 if "lakh" in unit else 1

    def cell(key: str) -> str:
        return shown.get(key, money(now[key], scale))

    def statement(title: str, rows: list[tuple[str, str, str]]) -> Sheet:
        page = Sheet()
        page.title(firm)
        page.title(title, 12)
        page.line(f"(All amounts {unit}, unless stated otherwise)")
        head = ["Particulars", "Note", f"March 31, {year}", f"March 31, {year - 1}"]
        page.table([head, *([a, n, cell(k), money(before[k], scale)] for a, n, k in rows)], edges, ruled)
        return page

    front = Sheet()
    front.title(firm, 20)
    front.title(f"Annual Report {year - 1}-{year % 100:02d}", 16)
    front.line("This document is synthetic test data. The company does not exist.")
    contents = Sheet()
    contents.title("Contents")
    for name in (
        "Directors report",
        "Balance Sheet",
        "Statement of Profit and Loss",
        "Notes to the financial statements",
    ):
        contents.line(name)
    story = Sheet()
    story.title("Directors report")
    for text in prose or ("The company manufactures ball bearings at its own plant.",):
        story.line(text)
    note = Sheet()
    note.title(firm)
    note.title("Notes to the financial statements", 12)
    note.line(f"Note 31: Other expenses ({unit})")
    note.table(
        [
            ["Particulars", f"March 31, {year}", f"March 31, {year - 1}"],
            *([a, cell(k), money(before[k], scale)] for a, k in NOTE),
        ],
        [50, 340, 440, 545],
        ruled,
    )
    note.line(f"Note 29: Employee benefits expense ({unit})")
    note.table(
        [
            ["Particulars", f"March 31, {year}", f"March 31, {year - 1}"],
            *([a, cell(k), money(before[k], scale)] for a, k in STAFF),
        ],
        [50, 340, 440, 545],
        ruled,
    )
    parts = Sheet()
    parts.title("Segment reporting", 12)
    parts.line(f"(All amounts {unit})")
    split = [(name, [Decimal(str(d["net_sales"])) for d in (now, before)]) for name in ("Bearings", "Other parts")]
    shares = {"Bearings": Decimal("0.75"), "Other parts": Decimal("0.25")}
    parts.table(
        [
            ["Particulars", f"March 31, {year}", f"March 31, {year - 1}"],
            ["Segment revenue", "", ""],
            *([name, *(money(v * shares[name], scale) for v in values)] for name, values in split),
            ["Total revenue", *(money(d["net_sales"], scale) for d in (now, before))],
        ],
        [50, 340, 440, 545],
        ruled,
    )
    end = f"for the year ended March 31, {year}"
    return pdf(
        [
            front,
            contents,
            story,
            statement(f"{basis} Balance Sheet as at March 31, {year}", BS),
            statement(f"{basis} Statement of Profit and Loss {end}", PL),
            note,
            parts,
        ]
    )
