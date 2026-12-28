from __future__ import annotations

import json
from typing import Any

import numpy as np
import yaml
from sklearn.metrics import precision_score
from sklearn.model_selection import StratifiedKFold

from app.contracts import ControlNote, Result, ReviewItem, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.nlp.thresholds import calibrate

BANDS = {"document_type": "document_type", "row_match": "row_match", "entity": "entity_match"}


def human_fix_log(items: list[ReviewItem]) -> list[dict[str, Any]]:
    """Every decided item with its model score and the person's decision."""
    return [
        {
            "item": i.id,
            "kind": i.kind,
            "subject": i.subject,
            "score": i.payload.get("score"),
            "right": i.status == "accepted",
            "correction": i.decision.get("correction") or {},
        }
        for i in items
        if i.status != "open"
    ]


def held_out_precision(scores: np.ndarray, labels: np.ndarray, precision: float) -> float | None:
    """Precision of cut-offs set on four fifths and tested on the rest."""
    if min(labels.sum(), (~labels).sum()) < 5 or len(labels) < 25:
        return None
    picked = np.zeros(len(labels), bool)
    for train, test in StratifiedKFold(5, shuffle=True, random_state=7).split(scores, labels):
        picked[test] = scores[test] >= calibrate(list(scores[train]), list(labels[train]), precision).accept
    return float(precision_score(labels, picked, zero_division=0.0)) if picked.any() else None


def rule_updates(fixes: list[dict[str, Any]], least: int, precision: float) -> dict[str, dict[str, Any]]:
    """Proposed cut-offs; a person must approve them before use."""
    out: dict[str, dict[str, Any]] = {}
    for kind, name in BANDS.items():
        rows = [f for f in fixes if f["kind"] == kind and isinstance(f["score"], int | float)]
        labels = np.array([f["right"] for f in rows], bool)
        if len(rows) < least or labels.all() or not labels.any():
            continue
        scores = np.array([f["score"] for f in rows], float)
        cut = calibrate(list(scores), list(labels), precision)
        out[name] = {
            "accept": cut.accept,
            "reject": cut.reject,
            "examples": len(rows),
            "held_out_precision": held_out_precision(scores, labels, precision),
        }
    return out


def extraction_examples(items: list[ReviewItem]) -> list[dict[str, Any]]:
    """Statement lines a person confirmed or refused, as training pairs."""
    return [
        {"label": i.payload["label"], "variable": i.payload["variable"], "match": i.status == "accepted"}
        for i in items
        if i.kind == "row_match" and i.status in ("accepted", "rejected") and "label" in i.payload
    ]


class CorrectionLearner(BaseAgent):
    manifest = manifest("M26.2", "Correction Learner", "worker", "ReviewItem", "ControlNote")
    sub_agents = {
        "Human-fix log": human_fix_log,
        "Rule updates": rule_updates,
        "Extraction examples": extraction_examples,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        ctx.check("ReviewItem", "read")
        items = ctx.services.store.find(ReviewItem, company_id=ctx.company_id, synthetic=ctx.synthetic)
        items = items if ctx.company_id else []
        fixes, examples = human_fix_log(items), extraction_examples(items)
        if not fixes:
            return Result.missing("decided review items")
        rule = ctx.config.load("packs")
        updates = rule_updates(fixes, rule["min_examples"], rule["wanted_precision"])
        folder = ctx.settings.data_path / "learning" / str(ctx.company_id)
        folder.mkdir(parents=True, exist_ok=True)
        lines = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in examples)
        (folder / "examples.jsonl").write_text(lines, encoding="utf-8")
        text = yaml.safe_dump({"approved": False, "bands": updates}, sort_keys=False)
        (folder / "thresholds-proposal.yaml").write_text(text, encoding="utf-8")
        values = {"fixes": len(fixes), "examples": len(examples), "proposed": updates}
        return Result.of([ControlNote(agent_id="M26.2", topic="corrections", values=values)])
