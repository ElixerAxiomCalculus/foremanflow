from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from urllib.parse import unquote_plus

from rapidfuzz import fuzz

from app.contracts import CompanyProfile

LEGAL = r"\b(private|pvt|limited|ltd|llp|inc|corp|corporation|company|co|plc|gmbh|ag|ab|sa)\b\.?"
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _plain(text: str) -> str:
    return re.sub(r"[^a-z0-9.]+", " ", unquote_plus(unquote_plus(text)).lower()).strip()


def _telling(value: Decimal) -> bool:
    """Ignore short numbers and years, which appear in any URL."""
    digits = "".join(map(str, value.normalize().as_tuple().digits))
    return len(digits) >= 3 and not (value == value.to_integral_value() and 1900 <= abs(value) <= 2100)


@dataclass(frozen=True)
class Confidential:
    """Words and figures that may never leave the machine."""

    names: tuple[str, ...]
    figures: frozenset[Decimal]

    @classmethod
    def of(cls, profile: CompanyProfile) -> Confidential:
        full = _plain(profile.name)
        core = re.sub(r"\s+", " ", re.sub(LEGAL, " ", full)).strip()
        names = tuple(n for n in dict.fromkeys((full, core, profile.company_id or "")) if len(n) >= 4)
        return cls(names, frozenset(f.value.normalize() for f in profile.figures if _telling(f.value)))


def leak_in(text: str, terms: Confidential) -> str | None:
    """Kind of confidential content found in outbound text, or None."""
    plain = _plain(text)
    squeezed = plain.replace(" ", "")
    for name in terms.names:
        if name.replace(" ", "") in squeezed:
            return "name"
        if len(plain) >= len(name) >= 8 and fuzz.partial_ratio(name, plain) >= 90:
            return "name"
    for raw in NUMBER.findall(unquote_plus(unquote_plus(text))):
        try:
            if Decimal(raw.replace(",", "")).normalize() in terms.figures:
                return "figure"
        except InvalidOperation:
            continue
    return None
