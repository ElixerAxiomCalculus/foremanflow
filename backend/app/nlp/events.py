from __future__ import annotations

import re
from typing import Any

from app.nlp.hub import ModelHub
from app.nlp.thresholds import Band


def candidates(texts: list[str], classes: dict[str, Any], names: list[str]) -> list[tuple[int, str]]:
    """Text and class pairs that share a cue word."""
    out = []
    for i, text in enumerate(texts):
        low = text.lower()
        for name in names:
            if any(re.search(rf"\b{re.escape(w)}", low) for w in classes[name]["words"]):
                out.append((i, name))
    return out


def classify(
    models: ModelHub, texts: list[str], classes: dict[str, Any], names: list[str], cut: Band
) -> dict[int, tuple[str, float]]:
    """Best supported event class of each text; unsupported texts are left out."""
    pairs = [(i, c, claim) for i, c in candidates(texts, classes, names) for claim in classes[c]["claims"]]
    scores = models.entail_pairs([(texts[i], claim) for i, _, claim in pairs])
    best: dict[int, tuple[str, float]] = {}
    for (i, name, _), score in zip(pairs, scores, strict=True):
        if cut.decide(score) == "accept" and score > best.get(i, ("", 0.0))[1]:
            best[i] = (name, round(score, 4))
    return best
