from __future__ import annotations

import asyncio
from collections import defaultdict
from typing import Any

import networkx as nx

from app.contracts import Edge, Fact, Problem, Record, Result, Task, Taxonomy, TechObservation
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.errors import Unavailable
from app.core.ids import slug
from app.nlp.hub import ModelHub

LABELS = ["manufacturing process", "machine"]


def combined(scores: list[float]) -> float:
    """Chance that at least one of several independent signs is right."""
    miss = 1.0
    for s in scores:
        miss *= 1 - min(max(s, 0.0), 0.99)
    return round(1 - miss, 4)


def firm_edges(rows: list[TechObservation]) -> dict[tuple[str, str], list[tuple[float, str, str]]]:
    """Quoted use of a capability by a firm; level 0 is no link."""
    out: dict[tuple[str, str], list[tuple[float, str, str]]] = defaultdict(list)
    for o in rows:
        if o.level and o.quote:
            out[(o.firm_id, f"technology:{o.capability}")].append((o.score or 0.7, o.quote, o.source_ref or ""))
    return out


def process_edges(models: ModelHub, rows: list[TechObservation]) -> dict[tuple[str, str], list[tuple[float, str, str]]]:
    """Processes and machines that the quote of a capability names."""
    out: dict[tuple[str, str], list[tuple[float, str, str]]] = defaultdict(list)
    for o in {(o.capability, o.quote): o for o in rows if o.level and o.quote}.values():
        for span in models.entities(o.quote or "", LABELS, 0.5):
            key = (f"technology:{o.capability}", f"process:{slug(span.text)}")
            out[key].append((span.score, o.quote or "", o.source_ref or ""))
    return out


def patent_and_paper_links(
    facts: list[Fact], capabilities: list[dict[str, Any]]
) -> dict[tuple[str, str], list[tuple[float, str, str]]]:
    """Patent classes and paper searches tied to a capability."""
    out: dict[tuple[str, str], list[tuple[float, str, str]]] = defaultdict(list)
    for f in facts:
        for c in capabilities:
            node = f"technology:{c['id']}"
            if f.topic == "patent" and any(k[:4] in c.get("cpc", []) for k in f.values.get("classes", [])):
                out[(f"patent:{f.subject}", node)].append((0.6, f.quote, f.source_ref))
                if f.firm_id:
                    out[(f.firm_id, node)].append((0.4, f.quote, f.source_ref))
            if f.topic == "papers" and any(t in f.subject.lower() for t in (c["name"], *c.get("terms", []))):
                out[(f"papers:{slug(f.subject)}", node)].append((0.6, f.statement, f.source_ref))
    return out


class TechnologyGraphBuilder(BaseAgent):
    manifest = manifest(
        "M10.4",
        "Technology Graph Builder",
        "small_model",
        "TechObservation Fact Taxonomy",
        "Edge",
        "small",
        timeout_s=900,
    )
    sub_agents = {
        "Firm-technology edges": firm_edges,
        "Technology-process edges": process_edges,
        "Patent and paper links": patent_and_paper_links,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        rows, facts, taxonomy = ctx.read(TechObservation), ctx.read(Fact), ctx.latest(Taxonomy)
        if not rows and not any(f.topic in ("patent", "papers") for f in facts):
            return Result.missing("technology evidence")
        listed: list[dict[str, Any]] = [c for c in taxonomy.capabilities if not c.get("proposed")] if taxonomy else []
        out: list[Record] = []
        problems: list[Problem] = []
        # Edges drawn from the company's own papers stay with the company.
        for owner in (None, ctx.company_id):
            mine = [o for o in rows if o.company_id == owner]
            groups = [
                ("uses", firm_edges(mine)),
                ("related_to", patent_and_paper_links([f for f in facts if f.company_id == owner], listed)),
            ]
            try:
                groups.append(("made_with", await asyncio.to_thread(process_edges, ctx.models, mine)))
            except Unavailable:
                problems = [Problem(code="no_model", message="Processes were not read")]
            out += self._edges(groups, owner)
        return Result.of(out, problems)

    def _edges(self, groups: list[Any], owner: str | None) -> list[Edge]:
        graph: Any = nx.MultiDiGraph()
        for relation, edges in groups:
            for (a, b), signs in edges.items():
                graph.add_edge(a, b, key=relation, signs=signs)
        out = []
        for a, b, relation, data in graph.edges(keys=True, data=True):
            best = max(data["signs"])
            out.append(
                Edge(
                    source=a,
                    target=b,
                    relation=relation,
                    confidence=combined([s[0] for s in data["signs"]]),
                    evidence=best[1],
                    source_ref=best[2],
                    company_id=owner,
                )
            )
        return out
