from __future__ import annotations

import json
from collections.abc import Iterable
from itertools import combinations
from typing import Any

import networkx as nx

from app.contracts import Edge, Fact, Firm, Problem, RawDocument, Record, Result, SourceTier, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.ids import slug
from app.nlp.names import normalise_name
from app.repository.vault import read_raw


def parent_links(files: list[tuple[RawDocument, dict[str, Any]]], facts: list[Fact]) -> list[Edge]:
    """Parent to child, from LEI parent records and from firms' own reports."""
    out = []
    for file, reply in files:
        name = reply["data"]["attributes"]["entity"]["legalName"]["name"]
        out.append(owner_edge(name, file.firm_id or "", 1.0, "LEI parent record", f"GLEIF {reply['data']['id']}", 1))
    for f in [f for f in facts if f.topic == "parent" and f.firm_id]:
        sure, tier = f.confidence, int(f.tier)
        out.append(owner_edge(f.values["value"], f.firm_id or "", sure, f.quote, f.source_ref, tier, f.company_id))
    return out


def owner_edge(
    parent: str, child: str, confidence: float, evidence: str, source: str, tier: int, company: str | None = None
) -> Edge:
    return Edge(
        source=slug(parent),
        target=child,
        relation="parent_of",
        confidence=confidence,
        evidence=evidence,
        source_ref=source,
        tier=SourceTier(tier),
        company_id=company,
    )


def subsidiaries(edges: Iterable[Edge]) -> dict[str, str]:
    """Firms with a parent; a structured source wins over a report."""
    out: dict[str, str] = {}
    for e in sorted(edges, key=lambda e: (-int(e.tier), e.confidence)):
        if e.source != e.target:
            out[e.target] = e.source
    return out


def related_parties(edges: list[Edge], firms: set[str]) -> list[tuple[str, str]]:
    """Pairs of listed firms under one owner, over any number of steps."""
    graph = nx.DiGraph((e.source, e.target) for e in edges if e.source != e.target)
    closure = nx.transitive_closure(graph, reflexive=True)
    pairs = set()
    for owner in graph:
        group = sorted(firms & set(closure.successors(owner)))
        pairs |= set(combinations(group, 2))
    return sorted(pairs)


class OwnershipLinker(BaseAgent):
    manifest = manifest("M10.2", "Ownership Linker", "worker", "RawDocument Firm Fact Edge", "Edge")
    sub_agents = {
        "Parent links": parent_links,
        "Subsidiary flags": subsidiaries,
        "Related-party edges": related_parties,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        firms = {f.firm_id: f for f in ctx.read(Firm)}
        facts = ctx.read(Fact)
        files, problems = [], []
        for file in [f for f in ctx.read(RawDocument) if f.doc_type == "lei_parent" and f.firm_id]:
            try:
                reply = json.loads(read_raw(ctx.settings, file.sha256))
                reply["data"]["attributes"]["entity"]["legalName"]["name"]
            except (ValueError, KeyError, TypeError):
                problems.append(Problem(code="unreadable", message="The parent record is not valid", subject=file.id))
                continue
            files.append((file, reply))
        direct = parent_links(files, facts)
        if not direct:
            return Result.missing("parent data")
        # A parent that is itself a listed firm keeps that firm's own ID.
        known = {slug(normalise_name(f.name)): i for i, f in firms.items()}
        direct = [e.model_copy(update={"source": known.get(slug(normalise_name(e.source)), e.source)}) for e in direct]
        out: list[Record] = [*direct]
        flags = subsidiaries(direct)
        open_pairs = related_parties([e for e in direct if e.company_id is None], set(firms))
        for a, b in related_parties(direct, {*firms, *flags}):
            if not {a, b} <= {*firms, "company"}:
                continue
            sure = min(e.confidence for e in direct if e.target in (a, b) and e.source == flags.get(e.target))
            private = None if (a, b) in open_pairs else ctx.company_id
            out.append(
                Edge(
                    source=a,
                    target=b,
                    relation="same_group",
                    confidence=sure,
                    evidence="shared owner",
                    company_id=private,
                )
            )
        return Result.of(out, problems)
