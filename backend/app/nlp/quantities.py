from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from functools import lru_cache

import pint

from app.contracts import Quantity

CURRENCIES = {
    "INR": ("₹", "rs", "rs.", "inr", "rupees"),
    "USD": ("$", "us$", "us $", "usd"),
    "EUR": ("€", "eur"),
    "JPY": ("¥", "jpy"),
    "SEK": ("sek",),
    "GBP": ("£", "gbp"),
}
SCALES = {
    "crore": Decimal(10**7),
    "crores": Decimal(10**7),
    "cr": Decimal(10**7),
    "lakh": Decimal(10**5),
    "lakhs": Decimal(10**5),
    "lac": Decimal(10**5),
    "lacs": Decimal(10**5),
    "million": Decimal(10**6),
    "millions": Decimal(10**6),
    "mn": Decimal(10**6),
    "billion": Decimal(10**9),
    "billions": Decimal(10**9),
    "bn": Decimal(10**9),
    "thousand": Decimal(10**3),
    "thousands": Decimal(10**3),
    "": Decimal(1),
}
NUMBER = r"\(?-?\d{1,3}(?:,\d{2,3})+(?:\.\d+)?\)?|\(?-?\d+(?:\.\d+)?\)?"
SCALE_WORDS = "|".join(sorted((s for s in SCALES if s), key=len, reverse=True))
MARKS = {mark: code for code, marks in CURRENCIES.items() for mark in marks}
MARK_WORDS = "|".join(re.escape(m) for m in sorted(MARKS, key=len, reverse=True))
MONEY = re.compile(
    rf"(?:(?P<before>{MARK_WORDS})\s*)?(?P<number>{NUMBER})(?:\s*(?P<scale>{SCALE_WORDS})\b)?\s*(?P<after>{MARK_WORDS})?",
    re.IGNORECASE,
)
HEADER = re.compile(
    rf"(?P<mark>{MARK_WORDS})?\s*\.?\s*(?:in)\s+(?:(?P<mark2>{MARK_WORDS})\s*)?(?P<scale>{SCALE_WORDS})\b"
    rf"(?:\s+of\s+(?P<mark4>{MARK_WORDS}))?|(?P<mark3>{MARK_WORDS})\s*(?P<scale2>{SCALE_WORDS})\b",
    re.IGNORECASE,
)
DASHES = {"-", "–", "—", "nil", "n/a", "na", ""}


def parse_number(text: str) -> Decimal | None:
    """Printed figure to a number; brackets mean negative and a dash means empty."""
    raw = text.strip().replace("\u00a0", " ").replace("−", "-")
    raw = re.sub(rf"^(?:{MARK_WORDS})\s*", "", raw, flags=re.IGNORECASE)
    raw = re.sub(r"[*#†‡]+$", "", raw).strip()
    if raw.lower() in DASHES:
        return None
    negative = raw.startswith("(") and raw.endswith(")")
    body = raw.strip("()").replace(",", "").replace(" ", "")
    if not re.fullmatch(r"-?\d+(?:\.\d+)?", body):
        return None
    try:
        value = Decimal(body)
    except InvalidOperation:
        return None
    return -value if negative else value


def money_unit(currency: str, scale: str) -> str:
    factor = SCALES[scale.lower()]
    names = {
        Decimal(10**7): "crore",
        Decimal(10**5): "lakh",
        Decimal(10**6): "million",
        Decimal(10**9): "billion",
        Decimal(10**3): "thousand",
        Decimal(1): "",
    }
    return f"{currency} {names[factor]}".strip()


def unit_in_header(text: str, currency: str = "INR") -> str | None:
    """Money unit such as "₹ in lakhs"; the currency argument is used when none is printed."""
    found = HEADER.search(text)
    if not found:
        return None
    mark = found["mark"] or found["mark2"] or found["mark3"] or found["mark4"]
    scale = found["scale"] or found["scale2"]
    return money_unit(MARKS[mark.lower()] if mark else currency, scale)


def split_unit(unit: str) -> tuple[str, Decimal]:
    """Currency and scale of a money unit."""
    currency, _, scale = unit.partition(" ")
    if currency not in CURRENCIES or scale.lower() not in SCALES:
        raise ValueError(f"unknown money unit {unit!r}")
    return currency, SCALES[scale.lower()]


def convert_money(value: Decimal, unit: str, target: str) -> Decimal:
    """Change the scale only; a currency change needs a dated rate."""
    (have, factor), (want, wanted) = split_unit(unit), split_unit(target)
    if have != want:
        raise ValueError(f"cannot convert {have} to {want} without a rate")
    return value * factor / wanted


def parse_quantity(text: str, default_unit: str | None = None) -> Quantity | None:
    """First number in a phrase, with its money unit, percent sign or default unit."""
    found = MONEY.search(text)
    if not found:
        return None
    value = parse_number(found["number"])
    if value is None:
        return None
    mark = found["before"] or found["after"]
    tail = text[found.end() :].lstrip()
    if mark or found["scale"]:
        unit = money_unit(MARKS[mark.lower()] if mark else "INR", found["scale"] or "")
    elif tail.startswith("%") or tail.lower().startswith(("percent", "per cent")):
        unit = "%"
    else:
        unit = default_unit or ""
    return Quantity(value=value, unit=unit, raw=found.group(0).strip())


@lru_cache
def units() -> pint.UnitRegistry:
    registry: pint.UnitRegistry = pint.UnitRegistry()
    registry.define("piece = [item] = pieces = pcs")
    registry.define("crore_pieces = 1e7 piece")
    return registry


def convert_unit(value: float, unit: str, target: str) -> float:
    """Convert a physical unit by unit algebra; raises when dimensions differ."""
    return float(units().Quantity(value, unit).to(target).magnitude)
