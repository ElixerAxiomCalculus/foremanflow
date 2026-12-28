from __future__ import annotations

from app.contracts import QualityFlag, Record


def changes(old: list[QualityFlag], found: list[QualityFlag], checks: tuple[str, ...]) -> list[Record]:
    """New flags, plus old ones that a re-reading has settled."""

    def key(f: QualityFlag) -> tuple[str, str | None, str | None, str, str]:
        return f.firm_id, f.fiscal_year, f.variable, f.check, f.severity

    now = {key(f) for f in found}
    before = {key(f): f for f in old if f.severity != "info" and f.check in checks}
    settled = [f.revise(severity="info", message=f"Settled: {f.message}") for k, f in before.items() if k not in now]
    return [*(f for f in found if key(f) not in before), *settled]
