from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.analysis.regression import paired, paired_cases, truth_case
from app.analysis.shapes import SHAPES
from app.contracts import ControlNote, Problem, Result, Task
from app.control.m02_gateway.prompt_registry import newest_version
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.hashing import sha256_bytes


def truth_jobs(rule: dict[str, Any], analysis: dict[str, Any]) -> dict[str, tuple[Any, ...]]:
    """One job per shape and seed."""
    options = (rule["firms"], analysis["leading_quantile"], analysis["leading_votes"])
    return {f"{shape}-{seed}": (shape, seed, *options) for shape in SHAPES for seed in rule["seeds"]}


def prompt_hash(root: Path, agent_id: str) -> str:
    text = newest_version(root, agent_id).read_text(encoding="utf-8")
    return sha256_bytes(text.encode())


def compare_prompts(current: dict[str, str], baseline: dict[str, Any], alpha: float) -> dict[str, Any]:
    """Each live prompt against the version last approved."""
    out: dict[str, Any] = {}
    for agent, digest in sorted(current.items()):
        known = baseline.get(agent, {"approved": None, "evaluated": {}})
        tested = known["evaluated"].get(digest)
        if tested is None:
            out[agent] = {"state": "not evaluated"}
        elif digest == known["approved"]:
            out[agent] = {"state": "approved", "passed": sum(tested.values()), "cases": len(tested)}
        else:
            before = known["evaluated"].get(known["approved"], {})
            result = paired_cases(tested, before, alpha)
            out[agent] = {"state": "worse" if result["worse"] else "not worse", **result}
    return out


def release_block(engine: dict[str, Any] | None, prompts: dict[str, Any]) -> list[str]:
    """Reasons that stop a release; empty means it may go out."""
    reasons = [] if engine else ["no stored engine baseline"]
    if engine:
        if not engine["cases"]:
            reasons.append("the engine baseline shares no case with this version")
        reasons += [f"engine {m} is worse than the baseline" for m, r in engine["metrics"].items() if r["worse"]]
    reasons += [f"prompt of {a}: {r['state']}" for a, r in prompts.items() if r["state"] in ("not evaluated", "worse")]
    return reasons


def read_baseline(root: Path, name: str) -> dict[str, Any]:
    path = root / "baselines" / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


class RegressionGate(BaseAgent):
    manifest = manifest("M25.3", "Regression Gate", "worker", "", "ControlNote")
    sub_agents = {
        "Synthetic-truth tests": truth_case,
        "Prompt version compare": compare_prompts,
        "Release block": release_block,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        rule = ctx.config.load("regression")
        jobs = truth_jobs(rule, ctx.config.load("analysis"))
        found = dict(zip(jobs, await ctx.compute_map(truth_case, list(jobs.values())), strict=True))
        stored = read_baseline(ctx.config.root, "engine")
        engine = paired(found, stored, rule) if stored else None
        root = ctx.settings.prompt_dir
        live = [a for a, agent in ctx.services.registry.agents.items() if agent.manifest.model_route == "qwen"]
        current = {a: prompt_hash(root, a) for a in live if (root / a).is_dir()}
        prompts = compare_prompts(current, read_baseline(ctx.config.root, "prompts"), rule["alpha"])
        reasons = release_block(engine, prompts)
        values = {"engine": engine, "prompts": prompts, "blocked": bool(reasons), "reasons": reasons}
        problems = [Problem(code="release_blocked", message=r) for r in reasons]
        note = ControlNote(agent_id="M25.3", topic="regression_gate", values=values)
        return Result(status="ok", records=[note], problems=problems)
