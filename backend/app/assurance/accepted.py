from __future__ import annotations

from app.contracts import Claim, Paragraph, Verdict
from app.nlp.slots import fill

CHECKERS = frozenset({"M22.1", "M22.2", "M22.3", "M22.4"})


def accepted(claims: list[Claim], verdicts: list[Verdict]) -> list[Claim]:
    """Claims that passed every checker; an unchecked claim is not accepted."""
    latest: dict[str, dict[str, str]] = {}
    for v in verdicts:
        latest.setdefault(v.claim_id, {})[v.checker] = v.decision
    good = []
    for claim in claims:
        seen = latest.get(claim.id, {})
        if seen.keys() >= CHECKERS and all(d == "pass" for d in seen.values()):
            good.append(claim)
    return good


def final_text(paragraph: Paragraph, claims: list[Claim]) -> list[str]:
    """Sentences with their figures; one with an unknown slot stays as it is."""
    out = []
    for sentence in paragraph.sentences:
        try:
            out.append(fill(sentence.text, claims))
        except KeyError:
            out.append(sentence.text)
    return out


def paragraph_verdict(paragraph: Paragraph, checker: str, reason: str | None, loop: int = 0) -> Verdict:
    return Verdict(
        claim_id=paragraph.id,
        claim_key=paragraph.section,
        checker=checker,
        round=loop,
        decision="drop" if reason else "pass",
        reason=reason or "",
    )


def claim_verdict(claim: Claim, checker: str, reason: str | None, loop: int, drop: bool = False) -> Verdict:
    return Verdict(
        claim_id=claim.id,
        claim_key=claim.key,
        checker=checker,
        round=loop,
        reason=reason or "",
        decision=("drop" if drop else "rewrite") if reason else "pass",
    )
