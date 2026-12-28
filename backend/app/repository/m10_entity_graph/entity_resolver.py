from __future__ import annotations

import re
from typing import Any

import pandas as pd

from app.contracts import Edge, Firm, Record, Result, ReviewItem, SourceTier, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.nlp.names import normalise_name
from app.nlp.thresholds import band


def same_identifier(a: Firm, b: Firm) -> bool | None:
    """True or False when both hold the same kind of identifier, else None."""
    shared = [k for k in ("cin", "lei", "cik") if a.identifiers.get(k) and b.identifiers.get(k)]
    return any(a.identifiers[k] == b.identifiers[k] for k in shared) if shared else None


def linkage(firms: list[Firm]) -> list[tuple[str, str, float]]:
    """Fellegi-Sunter match probability for name pairs, with fixed reviewed weights."""
    import splink.comparison_library as cl
    from splink import DuckDBAPI, Linker, SettingsCreator
    from splink.blocking_rule_library import CustomRule

    names = {f.firm_id: normalise_name(f.name) for f in firms}
    frame = pd.DataFrame(
        [
            {"unique_id": k, "name": v, "head": v.split(" ")[0] if v else "", "country": f.country}
            for f in firms
            for k, v in [(f.firm_id, names[f.firm_id])]
        ]
    )
    settings = SettingsCreator(
        link_type="dedupe_only",
        blocking_rules_to_generate_predictions=[CustomRule("substr(l.name, 1, 3) = substr(r.name, 1, 3)")],
        probability_two_random_records_match=0.05,
        comparisons=[
            cl.JaroWinklerAtThresholds("name", [0.97, 0.9]).configure(
                m_probabilities=[0.7, 0.18, 0.09, 0.03], u_probabilities=[0.001, 0.004, 0.03, 0.965]
            ),
            cl.ExactMatch("head").configure(m_probabilities=[0.95, 0.05], u_probabilities=[0.1, 0.9]),
            cl.ExactMatch("country").configure(m_probabilities=[0.9, 0.1], u_probabilities=[0.3, 0.7]),
        ],
    )
    api = DuckDBAPI()
    linker = Linker(api.register(frame.astype({"country": "string"})), settings, log_level="ERROR")
    found = linker.inference.predict(threshold_match_probability=0.01).as_pandas_dataframe()
    return sorted(
        (str(r["unique_id_l"]), str(r["unique_id_r"]), float(r["match_probability"])) for r in found.to_dict("records")
    )


def ambiguous(a: Firm, b: Firm, score: float) -> ReviewItem:
    return ReviewItem(
        kind="entity",
        subject=f"{a.firm_id} / {b.firm_id}",
        raised_by="M10.1",
        question=f"Are {a.name} and {b.name} the same company?",
        payload={"score": round(score, 4)},
    )


class EntityResolver(BaseAgent):
    manifest = manifest("M10.1", "Entity Resolver", "engine", "Firm", "Edge ReviewItem", timeout_s=300)
    sub_agents = {
        "Name normaliser": normalise_name,
        "CIN, LEI and CIK match": same_identifier,
        "Ambiguity queue": ambiguous,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        firms = {f.firm_id: f for f in ctx.read(Firm)}
        if not firms:
            return Result.missing("firms")
        cut = band(ctx.config.load("thresholds"), "entity_match")
        out: list[Record] = []
        settled: set[tuple[str, str]] = set()
        ids = sorted(firms)

        def link(a: str, b: str, score: float, how: str) -> None:
            out.append(
                Edge(source=a, target=b, relation="same_as", confidence=score, evidence=how, tier=SourceTier.STRUCTURED)
            )

        for i, a in enumerate(ids):
            for b in ids[i + 1 :]:
                verdict = same_identifier(firms[a], firms[b])
                if verdict is not None:
                    settled.add((a, b))
                    if verdict:
                        link(a, b, 1.0, "same registered identifier")
        pairs: list[Any] = linkage(list(firms.values())) if len(firms) > 1 else []
        for a, b, score in pairs:
            a, b = sorted((a, b))
            if (a, b) in settled:
                continue
            decision = cut.decide(score)
            # Names that differ only in a number are different firms.
            if re.findall(r"\d+", firms[a].name) != re.findall(r"\d+", firms[b].name):
                continue
            if decision == "accept":
                link(a, b, score, "name linkage")
            elif decision == "review":
                out.append(ambiguous(firms[a], firms[b], score))
        return Result.of(out)
