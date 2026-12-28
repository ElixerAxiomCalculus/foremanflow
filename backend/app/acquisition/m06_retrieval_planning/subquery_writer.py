from __future__ import annotations

from collections import Counter
from typing import Any

import numpy as np
from sklearn.feature_extraction.text import CountVectorizer

from app.contracts import Chunk, FetchJob, GapList, IndustryScope, Peer, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def split_question(key: str, need: dict[str, Any], words: dict[str, str]) -> str:
    """One narrow question for one gap."""
    return str(need["question"]).format(**words)


def grow_synonyms(texts: list[str], term: str, top: int = 3) -> list[str]:
    """Phrases that share the corpus contexts of the term."""
    if len(texts) < 5:
        return []
    counter = CountVectorizer(ngram_range=(1, 2), min_df=2, stop_words="english", binary=True)
    try:
        matrix = counter.fit_transform(texts).toarray().astype(float)
    except ValueError:
        return []
    names = list(counter.get_feature_names_out())
    if term not in names:
        return []
    column = matrix[:, names.index(term)]
    both = matrix.T @ column
    score = both / np.sqrt(matrix.sum(axis=0) * column.sum())
    ranked = Counter(dict(zip(names, score, strict=True))).most_common(top + 10)
    head = set(term.split())
    return [n for n, s in ranked if n != term and s > 0.6 and " " in n and set(n.split()) & head][:top]


def variants(term: str, table: dict[str, list[str]]) -> list[str]:
    """Reviewed alternative names of the product."""
    return [term, *table.get(term.lower(), [])]


class SubqueryWriter(BaseAgent):
    manifest = manifest("M06.2", "Sub-query Writer", "worker", "GapList IndustryScope Peer Chunk", "FetchJob")
    sub_agents = {
        "Question splitter": split_question,
        "Synonym expander": grow_synonyms,
        "Language variants": variants,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        gaps = ctx.latest(GapList)
        if gaps is None:
            return Result.missing("gap list")
        table = ctx.config.load("retrieval")
        scope = ctx.latest(IndustryScope)
        codes = {c.system: c for c in scope.codes} if scope else {}
        # The public code description is used, never the founder's own words.
        product = codes["HS"].description.split(";")[0].lower() if "HS" in codes else ""
        names = {p.firm_id: p.name for p in ctx.read(Peer)}
        grown = grow_synonyms([c.text for c in ctx.read(Chunk)], product) if product else []
        out: list[Record] = []
        for key in [*gaps.missing, *gaps.stale]:
            topic, _, firm = key.partition(":")
            need = table["needs"][topic]
            words = {"firm": names.get(firm, ""), "product": product, "hs": codes["HS"].code if "HS" in codes else ""}
            forms = [split_question(key, need, words)]
            if topic == "papers" and product:
                forms = [*variants(product, table["variants"]), *grown]
            for question in [f for f in dict.fromkeys(forms) if f.strip()]:
                firm_id = None if firm == "*" else firm
                out.append(FetchJob(question=question, topic=topic, source_id="unrouted", url="", firm_id=firm_id))
        return Result.of(out)
