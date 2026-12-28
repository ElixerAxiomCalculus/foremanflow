from __future__ import annotations

from collections import defaultdict
from typing import Any

import yaml

from app.analysis.textrank import phrase_clusters
from app.contracts import Chunk, Fact, IndustryScope, Problem, Result, Task, Taxonomy
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def propose_capabilities(
    patents: list[Fact], clusters: list[list[str]], known: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Patent-class groups and phrase clusters that the list does not cover yet."""
    covered = {c for k in known for c in k.get("cpc", [])}
    groups: dict[str, set[str]] = defaultdict(set)
    for f in patents:
        for code in f.values.get("classes", []):
            groups[code].add(f.values.get("family", f.id))
    out = [
        {
            "id": f"class_{code.lower()}",
            "name": f"patent group {code}",
            "families": len(members),
            "source": "patent class",
        }
        for code, members in sorted(groups.items(), key=lambda p: (-len(p[1]), p[0]))
        if len(members) >= 2 and code[:4] not in covered
    ]
    terms = {t.lower() for k in known for t in k["terms"]}
    for number, phrases in enumerate(clusters, start=1):
        fresh = [p for p in phrases if not any(p in t or t in p for t in terms)]
        if len(fresh) >= 2:
            out.append(
                {"id": f"phrases_{number}", "name": " / ".join(fresh), "terms": fresh, "source": "phrase cluster"}
            )
    return out


def level_definitions(table: dict[str, Any]) -> dict[int, str]:
    return {int(k): str(v) for k, v in table["levels"].items()}


def checked_weights(capabilities: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], bool]:
    """Weights scaled to one, and whether they had to be scaled."""
    total = sum(float(c["weight"]) for c in capabilities)
    exact = abs(total - 1) < 1e-9
    return [{**c, "weight": float(c["weight"]) / total} for c in capabilities], exact


class TechnologyTaxonomyBuilder(BaseAgent):
    manifest = manifest("M14.1", "Technology Taxonomy Builder", "engine", "Fact Chunk IndustryScope", "Taxonomy")
    sub_agents = {
        "Capability list": propose_capabilities,
        "Level definitions": level_definitions,
        "Weights for approval": checked_weights,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        scope = ctx.latest(IndustryScope)
        nic = {c.code for c in scope.codes if c.system == "NIC"} if scope else set()
        table = ctx.config.load("taxonomy/bearings")
        if scope is not None and nic and not nic & set(table["nic"]):
            return Result.missing("capability list for this industry")
        rules = ctx.config.load("rules/technology")["phrases"]
        facts = [f for f in ctx.read(Fact) if f.topic == "patent"]
        texts = [f.statement for f in facts] + [c.text for c in ctx.read(Chunk) if c.section is None][:300]
        proposed = propose_capabilities(
            facts, phrase_clusters(texts, rules["clusters"], rules["top_terms"]), table["capabilities"]
        )
        capabilities, exact = checked_weights(table["capabilities"])
        record = Taxonomy(
            capabilities=[{**c, "levels": level_definitions(table)} for c in capabilities]
            + [{**p, "proposed": True} for p in proposed],
            approved=bool(table["approved"]),
            label="approved list" if table["approved"] else "unapproved list",
        )
        if proposed:
            folder = ctx.settings.data_path / "taxonomy"
            folder.mkdir(parents=True, exist_ok=True)
            text = yaml.safe_dump(
                {"industry": table["industry"], "approved": False, "proposed": proposed}, sort_keys=False
            )
            (folder / f"{table['industry']}-proposal.yaml").write_text(text, encoding="utf-8")
        problems = [] if exact else [Problem(code="weights", message="Capability weights were scaled to add up to one")]
        return Result.of([record], problems)
