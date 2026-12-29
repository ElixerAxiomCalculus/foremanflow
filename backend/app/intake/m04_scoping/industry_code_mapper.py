from __future__ import annotations

import re

import bm25s

from app.contracts import CodeMatch, IndustryScope, Problem, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def words(text: str) -> str:
    """Plural endings removed, so bearing and bearings meet."""
    return " ".join(w[:-1] if len(w) > 4 and w.endswith("s") else w for w in re.findall(r"[a-z]+", text.lower()))


def lookup(product: str, titles: dict[str, str], prefixes: list[str] | None = None) -> list[tuple[str, float]]:
    """BM25 over official titles, kept inside the concordance when one exists."""
    codes = [c for c in titles if prefixes is None or any(c.startswith(p) for p in prefixes)]
    if not codes:
        return []
    index = bm25s.BM25()
    index.index(bm25s.tokenize([words(titles[c]) for c in codes], show_progress=False), show_progress=False)
    tokens = bm25s.tokenize(words(product), return_ids=False, show_progress=False)[0]
    scores = index.get_scores(tokens) if tokens else [0.0] * len(codes)
    return sorted(((c, float(s)) for c, s in zip(codes, scores, strict=True) if s > 0), key=lambda p: (-p[1], p[0]))


def nic_lookup(product: str, titles: dict[str, str]) -> list[tuple[str, float]]:
    return lookup(product, titles)


def hs_lookup(product: str, titles: dict[str, str], prefixes: list[str] | None) -> list[tuple[str, float]]:
    return lookup(product, titles, prefixes)


def naics_lookup(product: str, titles: dict[str, str], prefixes: list[str] | None) -> list[tuple[str, float]]:
    return lookup(product, titles, prefixes)


class IndustryCodeMapper(BaseAgent):
    manifest = manifest("M04.2", "Industry Code Mapper", "worker", "IndustryScope", "IndustryScope")
    sub_agents = {"NIC lookup": nic_lookup, "HS lookup": hs_lookup, "NAICS lookup": naics_lookup}

    async def run(self, task: Task, ctx: Context) -> Result:
        scope = ctx.latest(IndustryScope)
        if scope is None:
            return Result.missing("industry scope")
        if scope.decision == "rejected":
            return Result.of([scope.revise(codes=[])])
        table = ctx.config.load("scope/codes")
        nic = [c for c in scope.codes if c.system == "NIC"]
        if not nic:
            found = nic_lookup(scope.product, table["NIC"])[:3]
            nic = [CodeMatch(system="NIC", code=c, description=table["NIC"][c], score=s) for c, s in found]
        row = table["concordance"].get(nic[0].code) if nic else None
        codes = list(nic)
        for system, find in (("HS", hs_lookup), ("NAICS", naics_lookup)):
            hits = find(scope.product, table[system], row[system] if row else None)
            if hits:
                code, score = hits[0]
                codes.append(
                    CodeMatch.model_validate(
                        {"system": system, "code": code, "description": table[system][code], "score": score}
                    )
                )
        problems = [] if codes else [Problem(code="no_code", message="No industry code fits; please set one at C1")]
        return Result.of([scope.revise(codes=codes)], problems)
