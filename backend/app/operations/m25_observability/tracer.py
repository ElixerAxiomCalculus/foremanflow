from __future__ import annotations

from typing import Any

import numpy as np

from app.contracts import ControlNote, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def node_trace(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{k: r[k] for k in ("step", "agent_id", "status", "seconds", "tokens")} for r in rows]


def token_log(rows: list[dict[str, Any]]) -> dict[str, int]:
    """Tokens used by each agent."""
    out: dict[str, int] = {}
    for row in rows:
        if row["tokens"]:
            out[row["agent_id"]] = out.get(row["agent_id"], 0) + row["tokens"]
    return out


def latency(rows: list[dict[str, Any]]) -> dict[str, float]:
    seconds = np.array([r["seconds"] for r in rows] or [0.0])
    return {
        "total": float(seconds.sum()),
        "median": float(np.median(seconds)),
        "p95": float(np.percentile(seconds, 95)),
    }


class Tracer(BaseAgent):
    manifest = manifest("M25.1", "Tracer", "worker", "", "ControlNote")
    sub_agents = {"Node trace": node_trace, "Token and cost log": token_log, "Latency": latency}

    async def run(self, task: Task, ctx: Context) -> Result:
        rows = ctx.services.store.traces(ctx.run_id or "", kinds=("agent",))
        if not rows:
            return Result.missing("trace rows")
        slow = sorted(node_trace(rows), key=lambda r: -r["seconds"])[:10]
        failed = sorted({r["agent_id"] for r in rows if r["status"] == "failed"})
        values = {
            "events": len(rows),
            "agents": len({r["agent_id"] for r in rows}),
            "tokens": token_log(rows),
            "latency": latency(rows),
            "slowest": slow,
            "failed": failed,
        }
        return Result.of([ControlNote(agent_id="M25.1", topic="trace_summary", values=values)])
