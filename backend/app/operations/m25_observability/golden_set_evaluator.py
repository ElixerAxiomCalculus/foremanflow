from __future__ import annotations

import io
from collections.abc import Sequence
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import precision_recall_fscore_support

from app.contracts import Claim, ControlNote, Observation, Peer, RawDocument, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.ids import slug
from app.nlp.quantities import convert_money, parse_number
from app.repository.vault import read_raw

Key = tuple[str, str, str]


def interval(hits: Sequence[bool], seed: int = 7, draws: int = 2000) -> tuple[float, float]:
    """95 percent bootstrap interval of a share."""
    data = np.asarray(hits, float)
    means = np.random.default_rng(seed).choice(data, (draws, len(data))).mean(axis=1)
    low, high = np.quantile(means, [0.025, 0.975])
    return float(low), float(high)


def share(hits: Sequence[bool]) -> dict[str, Any]:
    if not hits:
        return {"status": "not measured", "n": 0}
    low, high = interval(hits)
    return {"status": "measured", "value": float(np.mean(hits)), "low": low, "high": high, "n": len(hits)}


def extraction_accuracy(found: dict[Key, float], truth: dict[Key, float]) -> dict[str, Any]:
    """Exact match of extracted figures; a missing figure counts as wrong."""
    hits = [k in found and abs(found[k] - v) <= 1e-9 * max(1.0, abs(v)) for k, v in sorted(truth.items())]
    out = share(hits)
    read = [k for k in truth if k in found]
    if read:
        out["precision"] = float(np.mean([abs(found[k] - truth[k]) <= 1e-9 * max(1.0, abs(truth[k])) for k in read]))
    return out


def peer_recall(found: set[str], truth: set[str]) -> dict[str, Any]:
    """Recall and precision against a hand-made peer list."""
    if not truth:
        return share([])
    names = sorted(found | truth)
    precision, recall, _, _ = precision_recall_fscore_support(
        [n in truth for n in names], [n in found for n in names], average="binary", zero_division=0.0
    )
    return share([n in found for n in sorted(truth)]) | {"recall": float(recall), "precision": float(precision)}


def claim_traceability(claims: list[Claim], known: Any) -> dict[str, Any]:
    """Share of claim figures whose record exists."""
    return share([known(slot.record_id) for claim in claims for slot in claim.slots.values()])


class GoldenSetEvaluator(BaseAgent):
    manifest = manifest("M25.2", "Golden-set Evaluator", "worker", "RawDocument Observation Peer Claim", "ControlNote")
    sub_agents = {
        "Extraction accuracy": extraction_accuracy,
        "Peer recall": peer_recall,
        "Claim traceability": claim_traceability,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        figures: dict[Key, float] = {}
        peers: set[str] = set()
        unit = ctx.config.get("variables", "canonical_unit")
        for file in [f for f in ctx.read(RawDocument) if f.doc_type in ("golden_figures", "golden_peers")]:
            frame = pd.read_csv(io.BytesIO(read_raw(ctx.settings, file.sha256)), dtype=str, keep_default_na=False)
            if file.doc_type == "golden_peers":
                peers |= {slug(f) for f in frame["firm"]}
                continue
            for row in frame.to_dict("records"):
                value = parse_number(row["value"])
                if value is not None:
                    key = (slug(row["firm"]), row["fiscal_year"], row["variable"])
                    figures[key] = float(convert_money(value, row["unit"], unit))
        printed: dict[Key, float] = {}
        for o in ctx.read(Observation, history=True):
            key = (o.firm_id, o.fiscal_year, o.variable)
            if o.stage == "verified" and not o.comparative and key in figures:
                printed[key] = float(convert_money(o.value, o.unit, unit))
        chosen = {p.firm_id for p in ctx.read(Peer) if p.decision == "include"}
        store = ctx.services.store
        values = {
            "extraction_accuracy": extraction_accuracy(printed, figures),
            "peer_recall": peer_recall(chosen, peers),
            "claim_traceability": claim_traceability(ctx.read(Claim), lambda i: store.get(i) is not None),
        }
        out: list[Record] = [ControlNote(agent_id="M25.2", topic="evaluation", values=values)]
        return Result.of(out)
