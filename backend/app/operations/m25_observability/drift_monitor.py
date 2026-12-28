from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

import numpy as np

from app.contracts import ControlNote, ParsedDocument, Problem, RawDocument, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def control_limits(rate: float, n: int, sigmas: float) -> tuple[float, float]:
    """Limits of a share chart around the past rate."""
    spread = sigmas * float(np.sqrt(rate * (1 - rate) / n))
    return max(0.0, rate - spread), min(1.0, rate + spread)


def source_failures(before: tuple[float, float], now: tuple[float, float], rule: dict[str, Any]) -> dict[str, Any]:
    """Good and bad fetches since the last look against all earlier ones."""
    past, fresh = sum(before), sum(now)
    if past < rule["min_before"] or fresh < rule["min_now"]:
        return {"state": "too few fetches", "past": past, "now": fresh}
    # One added failure keeps the limits open for a source that never failed.
    rate = (before[1] + 1) / (past + 2)
    _, high = control_limits(rate, int(fresh), rule["sigmas"])
    share = now[1] / fresh
    return {"state": "alert" if share > high else "in control", "rate": share, "limit": high, "now": fresh}


def stability_index(old: list[float], new: list[float], bins: int) -> float:
    """Population stability index over the quantile bins of the older values."""
    edges = np.unique(np.quantile(old, np.linspace(0, 1, bins + 1)[1:-1]))
    shares = []
    for values in (old, new):
        counts = np.bincount(np.searchsorted(edges, values, side="right"), minlength=len(edges) + 1)
        shares.append((counts + 0.5) / (counts.sum() + 0.5 * len(counts)))
    return float(((shares[1] - shares[0]) * np.log(shares[1] / shares[0])).sum())


def page_layout_changes(
    pages: dict[str, list[tuple[datetime, float]]], now: datetime, rule: dict[str, Any]
) -> dict[str, Any]:
    """Text on recent pages of each source against its older pages."""
    out = {}
    cut = now - timedelta(days=rule["recent_days"])
    for source, rows in sorted(pages.items()):
        old, new = [v for t, v in rows if t < cut], [v for t, v in rows if t >= cut]
        if min(len(old), len(new)) < rule["min_pages"]:
            out[source] = {"state": "too few pages", "old": len(old), "new": len(new)}
            continue
        index = stability_index(old, new, rule["bins"])
        out[source] = {"state": "alert" if index > rule["limit"] else "in control", "index": index}
    return out


def accuracy_trend(results: list[dict[str, Any]], sigmas: float) -> dict[str, Any]:
    """Latest measured accuracy against the control limits of the earlier ones."""
    known = [r for r in results if r.get("status") == "measured"]
    if len(known) < 2:
        return {"state": "not measured", "runs": len(known)}
    *earlier, last = known
    n = sum(r["n"] for r in earlier)
    rate = (sum(r["value"] * r["n"] for r in earlier) + 1) / (n + 2)
    low, _ = control_limits(rate, last["n"], sigmas)
    return {"state": "alert" if last["value"] < low else "in control", "value": last["value"], "limit": low}


class DriftMonitor(BaseAgent):
    manifest = manifest("M25.4", "Drift Monitor", "worker", "RawDocument ParsedDocument", "ControlNote")
    sub_agents = {
        "Source failures": source_failures,
        "Page-layout changes": page_layout_changes,
        "Accuracy trend": accuracy_trend,
    }

    def _since_last_look(self, ctx: Context, source: str) -> tuple[tuple[float, float], tuple[float, float]]:
        store = ctx.services.store
        before, now = [], []
        for side in ("good", "bad"):
            total, seen = store.counter(f"{side}:{source}"), store.counter(f"drift:{side}:{source}")
            before.append(seen)
            now.append(total - seen)
        return (before[0], before[1]), (now[0], now[1])

    async def run(self, task: Task, ctx: Context) -> Result:
        rule, store = ctx.config.load("drift"), ctx.services.store
        sources: dict[str, Any] = {}
        for name in ctx.config.load("sources")["sources"]:
            before, now = self._since_last_look(ctx, name)
            if sum(before) + sum(now) == 0:
                continue
            sources[name] = source_failures(before, now, rule["control"])
            # Few fetches stay open and count again at the next look.
            if sum(now) >= rule["control"]["min_now"]:
                store.count_up(f"drift:good:{name}", now[0])
                store.count_up(f"drift:bad:{name}", now[1])
        files = {f.id: f for f in ctx.read(RawDocument)}
        pages: dict[str, list[tuple[datetime, float]]] = defaultdict(list)
        for doc in ctx.read(ParsedDocument):
            if (file := files.get(doc.document_id)) is not None:
                name = str(file.options.get("source_id") or file.doc_type)
                pages[name] += [(file.fetched_at, float(len(p.text.split()))) for p in doc.pages]
        own = store.find(ControlNote, company_id=ctx.company_id, synthetic=ctx.synthetic) if ctx.company_id else []
        past = [n.values["extraction_accuracy"] for n in own if n.topic == "evaluation" and n.run_id != ctx.run_id]
        values = {
            "sources": sources,
            "layout": page_layout_changes(pages, ctx.clock.now(), rule["layout"]),
            "accuracy": accuracy_trend(past, rule["control"]["sigmas"]),
        }
        alerts = [f"source {k}" for k, v in sources.items() if v["state"] == "alert"]
        alerts += [f"layout of {k}" for k, v in values["layout"].items() if v["state"] == "alert"]
        alerts += ["extraction accuracy"] if values["accuracy"]["state"] == "alert" else []
        problems = [Problem(code="drift", message=f"Drift found: {a}", subject=a) for a in alerts]
        note = ControlNote(agent_id="M25.4", topic="drift", values=values | {"alerts": alerts})
        return Result(status="ok", records=[note], problems=problems)
