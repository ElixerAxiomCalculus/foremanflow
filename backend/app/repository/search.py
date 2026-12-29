from __future__ import annotations

from typing import Any

import bm25s
import lancedb
import numpy as np
import pyarrow as pa

from app.contracts import Chunk
from app.core.context import Context
from app.core.errors import Unavailable

SIZE = 1024
SCHEMA = pa.schema(
    [
        ("id", pa.string()),
        ("vector", pa.list_(pa.float32(), SIZE)),
        ("text", pa.string()),
        ("firm_id", pa.string()),
        ("document_id", pa.string()),
        ("section", pa.string()),
        ("synthetic", pa.bool_()),
    ]
)


def open_table(ctx: Context) -> Any:
    folder = ctx.settings.resolve(ctx.settings.vector_dir)
    folder.mkdir(parents=True, exist_ok=True)
    return lancedb.connect(folder).create_table("chunks", schema=SCHEMA, exist_ok=True)


def add_vectors(ctx: Context, chunks: list[Chunk], vectors: np.ndarray) -> None:
    rows = [
        {
            "id": c.id,
            "vector": v.tolist(),
            "text": c.text,
            "firm_id": c.firm_id or "",
            "document_id": c.document_id,
            "section": c.section or "",
            "synthetic": c.synthetic,
        }
        for c, v in zip(chunks, vectors, strict=True)
    ]
    if rows:
        open_table(ctx).merge_insert("id").when_not_matched_insert_all().execute(rows)


def metadata_filter(chunks: list[Chunk], firm_id: str | None = None, section: str | None = None) -> list[Chunk]:
    return [c for c in chunks if firm_id in (None, c.firm_id) and section in (None, c.section)]


def vector_search(
    ctx: Context, query: str, allowed: set[str], limit: int = 30, documents: set[str] | None = None
) -> list[str]:
    """Chunk ids by meaning."""
    vector = ctx.models.embed([query])[0]
    flag = "true" if ctx.synthetic else "false"
    inside = f"synthetic = {flag}"
    if documents is not None:
        # The files of another peer group must not take the places of the nearest passages.
        inside += f" AND document_id IN ({', '.join(repr(d) for d in sorted(documents))})"
    hits = open_table(ctx).search(vector).metric("cosine").where(inside, prefilter=True)
    return [h["id"] for h in hits.limit(limit * 4).to_list() if h["id"] in allowed][:limit]


def keyword_search(chunks: list[Chunk], query: str, limit: int = 30) -> list[str]:
    """Chunk ids by BM25."""
    if not chunks:
        return []
    index = bm25s.BM25()
    index.index(bm25s.tokenize([c.text for c in chunks], show_progress=False), show_progress=False)
    tokens = bm25s.tokenize(query, return_ids=False, show_progress=False)[0]
    if not tokens:
        return []
    scores = index.get_scores(tokens)
    return [chunks[i].id for i in np.argsort(-scores, kind="stable")[:limit] if scores[i] > 0]


def fuse(lists: list[list[str]], k: int = 60) -> list[str]:
    """Reciprocal rank fusion."""
    score: dict[str, float] = {}
    for ranked in lists:
        for place, item in enumerate(ranked, start=1):
            score[item] = score.get(item, 0.0) + 1 / (k + place)
    return sorted(score, key=lambda i: (-score[i], i))


def search(
    ctx: Context,
    chunks: list[Chunk],
    query: str,
    *,
    firm_id: str | None = None,
    section: str | None = None,
    top: int = 8,
) -> list[tuple[Chunk, float]]:
    """Both searches joined, then re-ranked; keyword only when no model is available."""
    pool = {c.id: c for c in metadata_filter(chunks, firm_id, section)}
    lists = [keyword_search(list(pool.values()), query)]
    try:
        documents = {c.document_id for c in pool.values()}
        lists.append(vector_search(ctx, query, set(pool), documents=documents) if pool else [])
        ids = fuse(lists)[:20]
        scores = ctx.models.rerank(query, [pool[i].text for i in ids])
    except Unavailable:
        ids = fuse(lists)[:20]
        scores = [1 / (1 + n) for n in range(len(ids))]
    ranked = sorted(zip(ids, scores, strict=True), key=lambda p: -p[1])
    return [(pool[i], s) for i, s in ranked[:top]]
