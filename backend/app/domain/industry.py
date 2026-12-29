from __future__ import annotations

import re

from app.contracts import IndustryScope

BEARING_CODES = {"HS": "8482", "NAICS": "332991"}


def is_bearings(scope: IndustryScope | None) -> bool:
    """The bearing texts, capability list and supply chain fit only this scope."""
    if scope is None:
        return False
    named = re.search(r"\bbearings?\b", scope.product.lower()) is not None
    return named or any(c.code.startswith(BEARING_CODES.get(c.system, "?")) for c in scope.codes)
