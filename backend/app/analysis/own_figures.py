"""Single figures the company gave, whatever part of the form they came from."""

from __future__ import annotations

from app.contracts import CompanyProfile
from app.nlp.quantities import convert_money


def own_number(profile: CompanyProfile, name: str) -> float | None:
    """A plain number from the form, or from a figure row."""
    value = profile.attributes.get(name)
    if isinstance(value, int | float) and not isinstance(value, bool):
        return float(value)
    figure = profile.figure(name)
    return float(figure.value) if figure else None


def own_money(profile: CompanyProfile, name: str, unit: str) -> float | None:
    figure = profile.figure(name)
    if figure is None:
        return None
    try:
        return float(convert_money(figure.value, figure.unit, unit))
    except ValueError:
        return None
