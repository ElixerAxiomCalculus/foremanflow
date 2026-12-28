from __future__ import annotations

import re

from app.contracts import Claim, Sentence

SLOT = re.compile(r"\{(c\d+)\.([a-z_][a-z0-9_]*)\}")


def check_sentences(
    sentences: list[Sentence], claims: list[Claim], lexicon: dict[str, list[str]], names: list[str]
) -> str | None:
    """Reason for rejecting a draft, or None when it is safe."""
    known = {c.key: c for c in claims}
    if not sentences:
        return "no sentences"
    for sentence in sentences:
        if not sentence.claim_keys:
            return "sentence without a claim"
        if any(key not in known for key in sentence.claim_keys):
            return "unknown claim id"
        for key, slot in SLOT.findall(sentence.text):
            if key not in known or slot not in known[key].slots:
                return f"unknown slot {key}.{slot}"
            if key not in sentence.claim_keys:
                return f"slot {key} not listed as a claim"
        outside = SLOT.sub(" ", sentence.text)
        if "{" in outside or "}" in outside:
            return "malformed slot"
        if re.search(r"\d", outside):
            return "digit outside a slot"
        words = set(re.findall(r"[a-z]+", outside.lower()))
        if hit := words & set(lexicon["number_words"]):
            return f"number word outside a slot: {sorted(hit)[0]}"
        for name in names:
            if len(name) > 2 and re.search(rf"\b{re.escape(name)}\b", outside, re.IGNORECASE):
                return "firm name outside a slot"
        if bad := banned_wording(outside, lexicon):
            return bad
    return None


def banned_wording(text: str, lexicon: dict[str, list[str]]) -> str | None:
    """First causal, promise or forecast pattern in the text."""
    for group in ("causal", "promise", "forecast"):
        for pattern in lexicon[group]:
            if re.search(rf"\b(?:{pattern})\b", text, re.IGNORECASE):
                return f"{group} wording: {pattern}"
    return None


def fill(text: str, claims: list[Claim]) -> str:
    """Replace every slot with the stored value."""
    known = {c.key: c for c in claims}
    return SLOT.sub(lambda m: known[m.group(1)].slots[m.group(2)].value, text)
