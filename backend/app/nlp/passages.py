from __future__ import annotations

from dataclasses import dataclass

from app.contracts import Chunk, Fact, Peer, RawDocument
from app.core.context import Context
from app.nlp.text import sentences, short_quote


@dataclass(frozen=True)
class Passage:
    """One sentence with its place and source."""

    text: str
    chunk: Chunk
    file: RawDocument | None

    @property
    def source(self) -> str:
        name = (self.file.title or self.file.origin) if self.file else self.chunk.document_id
        return f"{name}, p. {self.chunk.page}"

    def fact(self, topic: str, subject: str, statement: str, **more: object) -> Fact:
        """Fact with a short quote from this sentence."""
        values: dict[str, object] = {
            "firm_id": self.chunk.firm_id,
            "document_id": self.chunk.document_id,
            "source_ref": self.source,
            "tier": self.chunk.tier,
            "dated": self.file.published if self.file else None,
            "publisher": self.file.publisher if self.file else None,
            "company_id": self.chunk.company_id,
        }
        return Fact.model_validate(
            values
            | {"subject": subject, "topic": topic, "statement": statement, "quote": short_quote(self.text)}
            | more
        )


def passages(ctx: Context, firms: bool = True, kinds: tuple[str, ...] = ()) -> list[Passage]:
    """Sentences of stored text; for firms, only included peers and the company."""
    files = {f.id: f for f in ctx.read(RawDocument)}
    chosen = {p.firm_id for p in ctx.read(Peer) if p.decision == "include"} if "Peer" in ctx.manifest.reads else set()
    out = []
    for chunk in ctx.read(Chunk):
        file = files.get(chunk.document_id)
        if kinds and (file is None or file.doc_type not in kinds):
            continue
        if firms and (chunk.firm_id is None or (chosen and chunk.firm_id not in chosen and chunk.company_id is None)):
            continue
        out += [Passage(s, chunk, file) for s in sentences(chunk.text) if len(s) > 15]
    return out


def seen_documents(facts: list[Fact], topics: tuple[str, ...]) -> set[str]:
    return {f.document_id for f in facts if f.topic in topics and f.document_id}
