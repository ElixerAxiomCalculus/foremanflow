from __future__ import annotations

import json
from typing import Any

from app.contracts import Fact, Problem, RawDocument, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.nlp.passages import passages
from app.repository.vault import read_raw

FLOWS = {"X": "exports", "M": "imports"}


def trade_rows(reply: dict[str, Any]) -> list[dict[str, Any]]:
    """World totals by year, flow and product code."""
    return [
        {
            "year": int(r["refYear"]),
            "flow": FLOWS[r["flowCode"]],
            "hs": str(r["cmdCode"]),
            "value": float(r["primaryValue"]),
            "unit": "USD",
            "net_weight_kg": r.get("netWgt"),
        }
        for r in reply.get("data") or []
        if r.get("flowCode") in FLOWS and r.get("primaryValue") is not None
    ]


def duties_and_incentives(text: str, table: dict[str, list[str]]) -> str | None:
    low = text.lower()
    return next((k for k in ("duty", "incentive") if any(w in low for w in table[k])), None)


def regulation_changes(text: str, table: dict[str, list[str]]) -> bool:
    return any(w in text.lower() for w in table["regulation"])


class TradePolicyAgent(BaseAgent):
    manifest = manifest("M15.5", "Trade and Policy Agent", "worker", "RawDocument Chunk Fact", "Fact")
    sub_agents = {
        "Imports and exports": trade_rows,
        "Duties and incentives": duties_and_incentives,
        "Regulation changes": regulation_changes,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        table = ctx.config.load("rules/market")["policy"]
        old = ctx.read(Fact)
        traded = {f.document_id for f in old if f.topic == "trade"}
        ruled = {f.document_id for f in old if f.topic == "policy"}
        files = [f for f in ctx.read(RawDocument) if f.doc_type == "trade_data"]
        rows = passages(ctx, firms=False, kinds=("news", "market_report"))
        if not files and not rows:
            return Result.missing("trade data and policy news")
        out: list[Record] = []
        problems = []
        for file in [f for f in files if f.id not in traded]:
            try:
                found = trade_rows(json.loads(read_raw(ctx.settings, file.sha256)))
            except (ValueError, KeyError):
                problems.append(Problem(code="unreadable", message="The trade file is not valid", subject=file.id))
                continue
            for r in found:
                out.append(
                    Fact(
                        subject=f"HS {r['hs']} {r['flow']}",
                        topic="trade",
                        statement=f"India {r['flow']} of HS {r['hs']}, {r['year']}",
                        quote="",
                        source_ref="UN Comtrade",
                        document_id=file.id,
                        tier=file.tier,
                        dated=file.fetched_at.date(),
                        values=r,
                    )
                )
        for p in [p for p in rows if p.chunk.document_id not in ruled]:
            kind = duties_and_incentives(p.text, table) or ("regulation" if regulation_changes(p.text, table) else None)
            if kind:
                state = "dated" if p.file and p.file.published else "no date"
                out.append(
                    p.fact(
                        "policy",
                        kind,
                        f"Policy text about {kind}",
                        firm_id=None,
                        values={"kind": kind, "date_check": state},
                    )
                )
        return Result.of(out, problems)
