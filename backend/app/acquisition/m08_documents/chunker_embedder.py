from __future__ import annotations

import asyncio
import re

import numpy as np

from app.contracts import (
    Chunk,
    DocumentLabel,
    Page,
    ParsedDocument,
    Problem,
    RawDocument,
    Record,
    Result,
    SectionMap,
    Task,
)
from app.core.agent import BaseAgent, manifest
from app.core.context import Context, content_id
from app.core.errors import Unavailable
from app.nlp.hub import ModelHub
from app.repository.search import add_vectors


def split_page(page: Page, size: int) -> list[str]:
    """Whole paragraphs or sentences, joined up to the size limit."""
    blocks = [b.strip() for b in re.split(r"\n\s*\n|(?<=[.;:])\s*\n", page.text) if b.strip()]
    pieces = [s for b in blocks for s in (re.split(r"(?<=[.!?])\s+", b) if len(b) > size else [b])]
    out: list[str] = []
    for piece in pieces:
        if out and len(out[-1]) + len(piece) < size:
            out[-1] += "\n" + piece
        else:
            out += [piece[i : i + size] for i in range(0, len(piece), size)]
    return out


def embed_chunks(models: ModelHub, texts: list[str]) -> np.ndarray:
    return models.embed(texts)


class ChunkerEmbedder(BaseAgent):
    manifest = manifest(
        "M08.5",
        "Chunker and Embedder",
        "small_model",
        "RawDocument ParsedDocument SectionMap DocumentLabel Chunk",
        "Chunk",
        "small",
        timeout_s=3600,
    )
    sub_agents = {"Chunk splitter": split_page, "Embedding model": embed_chunks, "Index writer": add_vectors}

    async def run(self, task: Task, ctx: Context) -> Result:
        done = {c.document_id for c in ctx.read(Chunk)}
        docs = [d for d in ctx.read(ParsedDocument) if d.document_id not in done]
        if not docs and not done:
            return Result.missing("parsed documents")
        size = ctx.config.load("thresholds")["documents"]["chunk_chars"]
        maps = {s.document_id: s for s in ctx.read(SectionMap)}
        labels = {d.document_id: d.doc_type for d in ctx.read(DocumentLabel)}
        tiers = {f.id: f.tier for f in ctx.read(RawDocument)}
        chunks: list[Chunk] = []
        for doc in docs:
            section_of = {
                p: n
                for n, pages in (maps[doc.document_id].sections if doc.document_id in maps else {}).items()
                for p in pages
            }
            for page in doc.pages:
                figures_only = labels.get(doc.document_id) == "annual_report" and section_of.get(page.number) in (
                    "profit_and_loss",
                    "balance_sheet",
                    "cash_flow",
                )
                # Statement tables are read cell by cell, so only prose is indexed.
                if figures_only:
                    continue
                for text in split_page(page, size):
                    chunk = Chunk(
                        document_id=doc.document_id,
                        firm_id=doc.firm_id,
                        page=page.number,
                        text=text,
                        section=section_of.get(page.number),
                        tier=tiers.get(doc.document_id, 3),
                        synthetic=ctx.synthetic,
                    )
                    chunks.append(chunk)
        problems = []
        try:
            vectors = await asyncio.to_thread(embed_chunks, ctx.models, [c.text for c in chunks])
            named = [c.model_copy(update={"id": content_id(c)}) for c in chunks]
            await asyncio.to_thread(add_vectors, ctx, named, vectors)
        except Unavailable as error:
            problems.append(Problem(code="no_embeddings", message=f"Keyword search only: {error.message}"))
        out: list[Record] = [*chunks]
        return Result.of(out, problems)
