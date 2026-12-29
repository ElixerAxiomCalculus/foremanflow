from __future__ import annotations

from typing import Any

from app.contracts import CompanyProfile


def fields(form: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """All form fields with their group."""
    return {
        name: {**spec, "group": group}
        for group, block in form["groups"].items()
        for name, spec in block["fields"].items()
    }


def filled(profile: CompanyProfile) -> set[str]:
    """Field ids that hold a value."""
    have = {f.field_id for f in profile.figures} | {k for k, v in profile.attributes.items() if v is not None}
    have |= {n for n in ("name", "products", "processes", "markets") if getattr(profile, n)}
    return have | {"stage"}


def fits(spec: dict[str, Any], profile: CompanyProfile | None) -> bool:
    """A seller of services is not asked about machines, units and steel."""
    return not (spec.get("only") == "goods" and profile and profile.attributes.get("business") == "services")


def open_fields(profile: CompanyProfile | None, form: dict[str, Any]) -> list[str]:
    """Empty fields, required ones first."""
    stage = profile.stage if profile else "operating"
    have = filled(profile) if profile else set()
    required = [f for f in form["stages"][stage]["required"] if f not in have]
    rest = [f for f, s in fields(form).items() if f not in have and f not in required and fits(s, profile)]
    return required + rest
