from __future__ import annotations

from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

from app.contracts import SlotRef
from app.contracts.base import Record


def lookup(record: Record, path: str) -> Any:
    """Value at a slash-separated path inside a record."""
    node: Any = record.model_dump(mode="python")
    for part in path.split("/"):
        if isinstance(node, dict):
            node = node[part]
        elif isinstance(node, list | tuple):
            node = node[int(part)]
        else:
            raise KeyError(path)
    return node


def round_to(value: Any, places: int) -> Decimal:
    return Decimal(str(value)).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_EVEN)


def render(value: Any, style: str, unit: str = "INR crore") -> str:
    """One rounding rule per kind of figure."""
    if value is None:
        raise ValueError("a missing value cannot be written")
    if style == "text":
        return str(value)
    if style == "integer":
        return f"{round_to(value, 0):,}"
    if style == "percent":
        return f"{round_to(value, 1):,}%"
    if style == "share":
        return f"{round_to(100 * float(value), 1):,}%"
    if style == "ratio":
        return f"{round_to(value, 2):,}"
    if style == "money":
        currency, _, scale = unit.partition(" ")
        mark = {"INR": "₹"}.get(currency, f"{currency} ")
        amount = round_to(value, 1)
        return f"{'-' if amount < 0 else ''}{mark}{abs(amount):,} {scale}".strip()
    return f"{round_to(value, 2):,}"


def slot(record: Record, path: str, style: Any, unit: str = "INR crore") -> SlotRef:
    """Slot bound to the exact place its value came from."""
    return SlotRef(record_id=record.id, path=path, value=render(lookup(record, path), style, unit), format=style)
