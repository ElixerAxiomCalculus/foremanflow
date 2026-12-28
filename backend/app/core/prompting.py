from __future__ import annotations

from typing import Any, Literal

from app.contracts import Claim, Strict

QWEN_AGENTS = frozenset({"M01.1", "M01.6", "M03.1", "M21.4", "M24.3", "M24.5"})


class FounderMessage(Strict):
    """Words typed by the founder in the chat."""

    kind: Literal["founder"] = "founder"
    text: str


class ChoicePart(Strict):
    """A closed list taken from our own configuration."""

    kind: Literal["choices"] = "choices"
    label: str
    options: list[dict[str, str | int | float | bool | None]]


class ClaimPart(Strict):
    """A verified claim, shown to the model with slots only."""

    kind: Literal["claim"] = "claim"
    key: str
    section: str
    template: str
    slots: list[str]


PromptPart = FounderMessage | ChoicePart | ClaimPart


def claim_part(claim: Claim, templates: dict[str, Any]) -> ClaimPart:
    """Rebuild the text from our template so no fetched text can pass."""
    template = str(templates[claim.template_id]["text"])
    for name in claim.slots:
        template = template.replace("{" + name + "}", "{" + f"{claim.key}.{name}" + "}")
    return ClaimPart(key=claim.key, section=claim.section, template=template, slots=sorted(claim.slots))


def ensure_safe(parts: list[Any]) -> list[PromptPart]:
    """Reject anything that is not a claim, a closed list or a founder message."""
    for part in parts:
        if type(part) not in (FounderMessage, ChoicePart, ClaimPart):
            raise TypeError(f"{type(part).__name__} may not enter a Qwen prompt")
    return parts
