from __future__ import annotations

import asyncio
import re
from typing import Any

import numpy as np
from rapidfuzz import fuzz, process

from app.contracts import CodeMatch, IndustryScope, Problem, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.errors import Unavailable
from app.nlp.hub import ModelHub
from app.nlp.thresholds import Band, band


def parse_product(products: list[str]) -> str:
    """Main product in plain words."""
    text = re.sub(r"\b(manufactur\w*|maker|makers|of|high quality|premium)\b", " ", products[0].lower())
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 -]", " ", text)).strip()


def parse_process(stated: list[str], known: list[str]) -> list[str]:
    """Stated processes in the wording of the reviewed list."""
    found = [
        process.extractOne(
            s.lower().replace("-", " "),
            {k: k.replace("-", " ") for k in known},
            scorer=fuzz.token_sort_ratio,
            score_cutoff=80,
        )
        for s in stated
    ]
    return list(dict.fromkeys(f[2] for f in found if f))


def parse_market(stated: list[str], known: list[str]) -> list[str]:
    return parse_process(stated, known)


def full_titles(table: dict[str, Any]) -> dict[str, str]:
    """Class titles with the goods that belong to them."""
    out = {}
    for code, title in table["NIC"].items():
        prefixes = tuple(table["concordance"].get(code, {}).get("HS", []))
        goods = [t for c, t in table["HS"].items() if prefixes and c.startswith(prefixes)]
        out[code] = f"{title}. Includes: {'; '.join(goods)}" if goods else title
    return out


def rank_codes(models: ModelHub, product: str, titles: dict[str, str]) -> list[tuple[str, float]]:
    """Nearest titles by meaning, put in order by the cross-encoder."""
    codes, query = list(titles), f"manufacture of {product}"
    near = models.embed([titles[c] for c in codes]) @ models.embed([query])[0]
    short = [codes[i] for i in np.argsort(-near, kind="stable")[:10]]
    scores = models.rerank(query, [titles[c] for c in short])
    return sorted(zip(short, scores, strict=True), key=lambda p: -p[1])


def fitting(ranked: list[tuple[str, float]], limits: Band, margin: float) -> tuple[list[tuple[str, float]], bool]:
    """The one clear code, or up to three that a person must check; a rejected code is never shown."""
    near = [(c, s) for c, s in ranked[:3] if limits.decide(s) != "reject"]
    sure = bool(near) and limits.decide(near[0][1]) == "accept" and ranked[0][1] - ranked[1][1] >= margin
    return near[:1] if sure else near, sure


class ProductClassifier(BaseAgent):
    manifest = manifest(
        "M04.1", "Product Classifier", "small_model", "CompanyProfile", "IndustryScope", "small", timeout_s=600
    )
    sub_agents = {"Product parser": parse_product, "Process parser": parse_process, "Market parser": parse_market}

    async def run(self, task: Task, ctx: Context) -> Result:
        profile = ctx.profile()
        if profile is None or not profile.products:
            return Result.missing("product")
        table = ctx.config.load("scope/codes")
        limits = ctx.config.load("thresholds")
        product = parse_product(profile.products)
        processes = parse_process(profile.processes, table["processes"])
        markets = parse_market(profile.markets, table["markets"])
        scope = IndustryScope(product=product, process=", ".join(processes) or None, market=", ".join(markets) or None)
        if profile.attributes.get("business") == "services":
            # The list holds only manufacturers.
            return Result.of([scope.model_copy(update={"decision": "rejected"})])
        try:
            ranked = await asyncio.to_thread(rank_codes, ctx.models, product, full_titles(table))
        except Unavailable:
            problem = Problem(code="no_model", message="The industry code was not suggested")
            return Result.of([scope], [problem])
        found, sure = fitting(ranked, band(limits, "product_code"), limits["margins"]["product_code"])
        codes = [CodeMatch(system="NIC", code=c, description=table["NIC"][c], score=round(s, 4)) for c, s in found]
        decision = "accepted" if sure else "review"
        return Result.of(
            [
                scope.model_copy(
                    update={"codes": codes, "decision": decision, "margin": round(ranked[0][1] - ranked[1][1], 4)}
                )
            ]
        )
