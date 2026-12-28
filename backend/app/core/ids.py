from __future__ import annotations

import re

from app.contracts.base import new_id

__all__ = ["new_id", "slug"]


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
