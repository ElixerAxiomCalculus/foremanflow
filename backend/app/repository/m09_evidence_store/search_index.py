from __future__ import annotations

from app.contracts import Chunk, ControlNote, IndustryScope, Problem, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.repository.search import keyword_search, metadata_filter, open_table, search, vector_search


class SearchIndex(BaseAgent):
    manifest = manifest(
        "M09.4", "Search Index", "small_model", "Chunk IndustryScope", "ControlNote", "small", timeout_s=900
    )
    sub_agents = {"Vector search": vector_search, "Keyword search": keyword_search, "Metadata filter": metadata_filter}

    async def run(self, task: Task, ctx: Context) -> Result:
        chunks = ctx.read(Chunk)
        if not chunks:
            return Result.missing("indexed text")
        rows = open_table(ctx).count_rows()
        scope = ctx.latest(IndustryScope)
        hits = search(ctx, chunks, scope.product if scope else "products", top=3)
        values = {"chunks": len(chunks), "vectors": rows, "probe_hits": len(hits)}
        problems = [] if rows else [Problem(code="no_embeddings", message="Keyword search only")]
        return Result.of([ControlNote(agent_id="M09.4", topic="index", values=values)], problems)
