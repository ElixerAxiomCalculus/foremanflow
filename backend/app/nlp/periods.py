from __future__ import annotations

import re
from datetime import date

MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), start=1)}
LAST_DAY = {1: 31, 2: 28, 3: 31, 4: 30, 5: 31, 6: 30, 7: 31, 8: 31, 9: 30, 10: 31, 11: 30, 12: 31}
MONTH = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"


def period_end(text: str) -> date | None:
    """Year end printed in a column header; a bare year or 2024-25 means March."""
    low = text.lower()
    if m := re.search(rf"\b{MONTH}\.?,?\s*(?:\d{{1,2}}(?:st|nd|rd|th)?,?\s*)?(20\d\d)\b", low):
        month = MONTHS[m[1]]
        return date(int(m[2]), month, LAST_DAY[month])
    if m := re.search(r"\b\d{1,2}[./-](\d{1,2})[./-](20\d\d)\b", low):
        month = min(12, max(1, int(m[1])))
        return date(int(m[2]), month, LAST_DAY[month])
    if m := re.search(r"\b(20\d\d)\s*[-–/]\s*(\d{4}|\d{2})\b", low):
        return date(int(m[1][:2] + m[2][-2:]), 3, 31)
    if m := re.search(r"\b(?:fy\s*)?(20\d\d)\b", low):
        return date(int(m[1]), 3, 31)
    return None


def aligned_year(end: date, base_month: int = 3) -> str:
    """Base fiscal year that shares most months with a year ending on this date."""
    ahead = (end.month - base_month) % 12
    first = end.year if end.month <= base_month else end.year + 1
    return f"FY{first if ahead == 0 or ahead > 6 else first - 1}"


def label_of(end: date) -> str:
    return f"FY{end.year}"


def year_number(label: str) -> int:
    return int(re.sub(r"\D", "", label)[-4:])
