"""Content, seal and validity of industry packs."""

from __future__ import annotations

from datetime import date
from typing import Any

import yaml
from packaging.version import Version

from app.contracts import IndustryPack, IndustryScope
from app.core.hashing import sha256_bytes


def bundle(body: dict[str, Any]) -> tuple[str, str]:
    """YAML text of a pack body and the seal over it."""
    text = yaml.safe_dump(body, sort_keys=True, allow_unicode=True)
    return text, f"sha256:{sha256_bytes(text.encode())}"


def intact(pack: IndustryPack) -> bool:
    return bundle(pack.body)[1] == pack.signature


def industry_of(scope: IndustryScope | None) -> str | None:
    """National industry code that names the pack."""
    codes = sorted(c.code for c in scope.codes if c.system == "NIC") if scope else []
    return f"nic-{codes[0]}" if codes else None


def newest(packs: list[IndustryPack], industry: str | None) -> IndustryPack | None:
    mine = [p for p in packs if p.industry == industry]
    return max(mine, key=lambda p: Version(p.version)) if mine else None


def usable(pack: IndustryPack | None, today: date) -> bool:
    return pack is not None and intact(pack) and pack.valid_from <= today <= pack.valid_to
