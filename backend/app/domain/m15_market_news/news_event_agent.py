from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field
from datetime import date

from datasketch import MinHash, MinHashLSH

from app.contracts import Chunk, Fact, Firm, Peer, Problem, RawDocument, Record, Result, SourceTier, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.errors import Unavailable
from app.nlp.events import classify
from app.nlp.names import normalise_name
from app.nlp.text import sentences, short_quote
from app.nlp.thresholds import band
from app.repository.vault import read_raw


@dataclass
class Story:
    """One event text with every outlet that carried it."""

    text: str
    url: str
    publisher: str
    dated: date | None
    document_id: str
    firm_id: str | None = None
    company_id: str | None = None
    others: list[str] = field(default_factory=list)


def linked_firm(text: str, firms: dict[str, str]) -> str | None:
    """Firm whose plain name stands in the text; the longest name wins."""
    plain = f" {normalise_name(text)} "
    hits = [f for f, name in firms.items() if len(name) >= 4 and f" {name} " in plain]
    return max(hits, key=lambda f: len(firms[f])) if hits else None


def merge_duplicates(stories: list[Story], similarity: float) -> list[Story]:
    """MinHash over word pairs; the earliest copy is kept."""
    index = MinHashLSH(threshold=similarity, num_perm=128)
    kept: dict[str, Story] = {}
    for n, story in enumerate(sorted(stories, key=lambda s: (s.dated or date.max, s.publisher, s.url))):
        tokens = re.findall(r"\w+", story.text.lower())
        mark = MinHash(num_perm=128)
        for pair in zip(tokens, tokens[1:] or tokens, strict=False):
            mark.update(" ".join(pair).encode())
        same = [k for k in index.query(mark) if kept[k].firm_id == story.firm_id]
        if same:
            first = kept[sorted(same)[0]]
            if story.publisher != first.publisher and story.publisher not in first.others:
                first.others.append(story.publisher)
            continue
        key = f"{n:06d}"
        index.insert(key, mark)
        kept[key] = story
    return list(kept.values())


def read_index(data: bytes, document_id: str) -> list[Story]:
    """Titles, links and dates of a GDELT reply."""
    reply = json.loads(data or b"{}", strict=False)
    out = []
    for a in reply.get("articles", []):
        day = a.get("seendate", "")
        dated = date(int(day[:4]), int(day[4:6]), int(day[6:8])) if re.match(r"\d{8}", day) else None
        out.append(Story(a.get("title", ""), a.get("url", ""), a.get("domain", ""), dated, document_id))
    return out


class NewsEventAgent(BaseAgent):
    manifest = manifest(
        "M15.1", "News Event Agent", "small_model", "RawDocument Chunk Firm Peer Fact", "Fact", "small", timeout_s=1800
    )
    sub_agents = {"Event detector": read_index, "Duplicate merger": merge_duplicates, "Event type label": classify}

    async def run(self, task: Task, ctx: Context) -> Result:
        files = {f.id: f for f in ctx.read(RawDocument) if f.doc_type in ("news", "news_index")}
        if not files:
            return Result.missing("news")
        table = ctx.config.load("rules/events")
        done = {d for f in ctx.read(Fact) if f.topic == "event" for d in f.values.get("documents", [])}
        chosen = {p.firm_id for p in ctx.read(Peer) if p.decision == "include"}
        firms = {f.firm_id: normalise_name(f.name) for f in ctx.read(Firm) if not chosen or f.firm_id in chosen}
        stories: list[Story] = []
        for file in [f for f in files.values() if f.doc_type == "news_index" and f.id not in done]:
            stories += read_index(read_raw(ctx.settings, file.sha256), file.id)
        for chunk in ctx.read(Chunk):
            source = files.get(chunk.document_id)
            if source and source.id not in done:
                stories += [
                    Story(
                        s,
                        source.origin,
                        source.publisher or "unknown",
                        source.published,
                        source.id,
                        chunk.firm_id,
                        chunk.company_id,
                    )
                    for s in sentences(chunk.text)
                    if len(s) > 15
                ]
        for story in stories:
            story.firm_id = linked_firm(story.text, firms) or story.firm_id
        merged = merge_duplicates([s for s in stories if s.firm_id], table["duplicate_similarity"])
        cut = band(ctx.config.load("thresholds"), "event_class")
        try:
            found = await asyncio.to_thread(
                classify, ctx.models, [s.text for s in merged], table["classes"], list(table["classes"]), cut
            )
        except Unavailable:
            return Result.of([], [Problem(code="no_model", message="News was not classified")])
        out: list[Record] = []
        for i, (name, score) in sorted(found.items()):
            s = merged[i]
            values = {
                "event_type": name,
                "label": name.replace("_", " "),
                "publishers": [s.publisher, *s.others],
                "score": score,
                "documents": [s.document_id],
            }
            out.append(
                Fact(
                    firm_id=s.firm_id,
                    company_id=s.company_id,
                    subject=name,
                    topic="event",
                    statement=f"Event reported: {name.replace('_', ' ')}",
                    quote=short_quote(s.text, table["max_quote_chars"]),
                    source_ref=s.url,
                    document_id=s.document_id,
                    dated=s.dated,
                    tier=SourceTier.OPEN_WEB,
                    publisher=s.publisher,
                    confidence=0.5,
                    values=values,
                )
            )
        return Result.of(out)
