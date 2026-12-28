from __future__ import annotations

import numpy as np

from app.analysis.outliers import forest_scores, frontier_influence
from app.analysis.panel_cells import cells_of
from app.contracts import CoverageReport, Observation, Peer, Problem, QualityFlag, Record, Result, Task, VariableSet
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def odd_peers(shares: np.ndarray, seed: int, cut: float = 0.65) -> np.ndarray:
    """Rows a forest separates much faster than the rest."""
    found: np.ndarray = -forest_scores(np.log(shares), seed) > cut
    return found


def leave_one_out(X: np.ndarray, Y: np.ndarray, firms: list[str]) -> dict[str, float]:
    """Largest mean score change caused by each firm."""
    effect = frontier_influence(X, Y)
    return {f: float(max(effect[i] for i, g in enumerate(firms) if g == f)) for f in sorted(set(firms))}


def coverage(peers: list[Peer], firms: set[str]) -> tuple[int, int]:
    """Included peers, and those that already have a complete year."""
    chosen = {p.firm_id for p in peers if p.decision == "include"}
    return len(chosen), len(chosen & firms)


class PeerSetAuditor(BaseAgent):
    manifest = manifest(
        "M05.5",
        "Peer Set Auditor",
        "engine",
        "Peer Observation VariableSet",
        "QualityFlag CoverageReport",
        timeout_s=900,
    )
    sub_agents = {"Odd-peer test": odd_peers, "Leave-one-out effect": leave_one_out, "Coverage estimate": coverage}

    async def run(self, task: Task, ctx: Context) -> Result:
        peers, chosen = ctx.read(Peer), ctx.latest(VariableSet)
        if not peers or chosen is None:
            return Result.missing("peers and variables")
        names = chosen.inputs + chosen.outputs
        included = {p.firm_id for p in peers if p.decision == "include"}
        rows = [o for o in ctx.read(Observation) if o.company_id is None and o.firm_id in included]
        cells = {
            k: v
            for k, v in cells_of(rows, ctx.config.get("variables", "canonical_unit")).items()
            if all(v.get(n, 0) > 0 for n in names)
        }
        total, ready = coverage(peers, {f for f, _ in cells})
        out: list[Record] = [
            CoverageReport(firms_total=total, firms_complete=ready, dropped={}, missing={}, note="Before any fetching")
        ]
        if len(cells) < 8:
            return Result.of(out, [Problem(code="few_rows", message="Too few stored figures to test the peer set")])
        X = np.array([[v[n] for n in chosen.inputs] for v in cells.values()])
        Y = np.array([[v[n] for n in chosen.outputs] for v in cells.values()])
        firms = [f for f, _ in cells]
        for firm in sorted({f for f, odd in zip(firms, odd_peers(X / Y[:, :1], ctx.seed), strict=True) if odd}):
            out.append(
                QualityFlag(
                    firm_id=firm, check="odd_peer", severity="warn", message="Cost shares unlike the other peers"
                )
            )
        limit = ctx.config.load("analysis")["quality"]["influence"]
        for firm, effect in (await ctx.compute(leave_one_out, X, Y, firms)).items():
            if effect > limit:
                out.append(
                    QualityFlag(
                        firm_id=firm,
                        check="leave_one_out",
                        severity="warn",
                        statistic=effect,
                        message="Leaving this peer out moves the other scores",
                    )
                )
        return Result.of(out)
