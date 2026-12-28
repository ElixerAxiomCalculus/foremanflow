from __future__ import annotations

import re


def sentences(text: str) -> list[str]:
    """Plain sentence split that keeps decimals and common abbreviations whole."""
    joined = re.sub(r"\s+", " ", text)
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"“])", joined)
    out: list[str] = []
    for part in parts:
        if out and re.search(r"\b(?:Ltd|Pvt|Co|Inc|No|Dr|Mr|Ms|Rs|vs|approx)\.$", out[-1]):
            out[-1] += " " + part
        elif part.strip():
            out.append(part.strip())
    return out


def short_quote(text: str, limit: int = 240) -> str:
    """A quote no longer than the limit, cut at a word."""
    plain = re.sub(r"\s+", " ", text).strip()
    return plain if len(plain) <= limit else plain[:limit].rsplit(" ", 1)[0]
