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
            return "sentence without a claim, so leave that sentence out"
        if any(key not in known for key in sentence.claim_keys):
            return "unknown claim id, because claim_keys holds only the part before the dot"
        for key, slot in SLOT.findall(sentence.text):
            if key not in known or slot not in known[key].slots:
                return f"unknown slot {key}.{slot}"
            if key not in sentence.claim_keys:
                return f"slot {key} not listed as a claim"
        outside = SLOT.sub(" ", sentence.text)
        if "{" in outside or "}" in outside:
            return "malformed slot"
        if re.search(r"\d", outside):
            return "digit outside a slot, and every slot keeps its braces"
        words = set(re.findall(r"[a-z]+", outside.lower()))
        if hit := words & set(lexicon["number_words"]):
            return f"number word outside a slot: {sorted(hit)[0]}"
        for name in names:
            if len(name) > 2 and re.search(rf"\b{re.escape(name)}\b", outside, re.IGNORECASE):
                return "firm name outside a slot"
        if bad := banned_wording(outside, lexicon):
            return bad
    return changed_meaning(sentences, known, lexicon)


def changed_meaning(sentences: list[Sentence], known: dict[str, Claim], lexicon: dict[str, list[str]]) -> str | None:
    """A limit, a direction or a "not" that the claims do not share."""
    plain = {key: SLOT.sub(" ", claim.text) for key, claim in known.items()}
    denied = "|".join(lexicon["negation"])
    denies = {key: found(denied, text) for key, text in plain.items()}
    kept: dict[str, bool] = {}
    for sentence in sentences:
        text = SLOT.sub(" ", sentence.text)
        source = " ".join(plain[k] for k in sentence.claim_keys)
        for word in lexicon["meaning"]:
            if found(word, text) and not found(word, source):
                return f"'{word}' changes the meaning, because the claim does not say it"
        negative = found(denied, text)
        if negative and not any(denies[k] for k in sentence.claim_keys):
            return "a 'not' that the claim does not have"
        for key in sentence.claim_keys:
            kept[key] = kept.get(key, False) or negative
    lost = next((k for k, negative in kept.items() if denies[k] and not negative), None)
    return f"the 'not' of {lost} is missing" if lost else None


def found(pattern: str, text: str) -> bool:
    return re.search(rf"\b(?:{pattern})\b", text, re.IGNORECASE) is not None


def banned_wording(text: str, lexicon: dict[str, list[str]]) -> str | None:
    """First causal, promise or forecast pattern in the text."""
    for group in ("causal", "promise", "forecast"):
        for pattern in lexicon[group]:
            if found(pattern, text):
                return f"{group} wording: {pattern}"
    return None


def fill(text: str, claims: list[Claim]) -> str:
    """Replace every slot with the stored value."""
    known = {c.key: c for c in claims}
    return SLOT.sub(lambda m: known[m.group(1)].slots[m.group(2)].value, text)
