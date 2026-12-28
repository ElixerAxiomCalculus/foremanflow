from __future__ import annotations

from app.contracts import Observation


def printed(row: Observation, by_id: dict[str, Observation]) -> Observation:
    """Newest version that still holds the printed value."""
    while row.stage in ("normalised", "resolved") and row.supersedes in by_id:
        row = by_id[row.supersedes]
    return row
