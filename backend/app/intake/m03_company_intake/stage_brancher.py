from __future__ import annotations

from typing import Any

from app.contracts import CompanyProfile, Result, StageDecision, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def is_operating(profile: CompanyProfile) -> bool:
    return any(f.field_id == "net_sales" and f.status != "plan" for f in profile.figures)


def is_new_line(profile: CompanyProfile) -> bool:
    return is_operating(profile) and any(f.status == "plan" for f in profile.figures)


def is_plan_only(profile: CompanyProfile) -> bool:
    return bool(profile.figures) and all(f.status == "plan" for f in profile.figures)


def decide_stage(profile: CompanyProfile) -> tuple[Any, str]:
    """First matching row of the decision table; figures outrank the stated stage."""
    table = (
        (is_plan_only, "plan_only", "every figure is a plan"),
        (is_new_line, "new_line", "actual figures and a plan are both present"),
        (is_operating, "operating", "actual sales are present"),
    )
    for test, stage, reason in table:
        if test(profile):
            return stage, reason
    return profile.stage, "no sales figure yet, stated stage used"


class StageBrancher(BaseAgent):
    manifest = manifest("M03.4", "Stage Brancher", "worker", "CompanyProfile", "StageDecision")
    sub_agents = {
        "Operating firm": is_operating,
        "New product line": is_new_line,
        "Plan-only start-up": is_plan_only,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        profile = ctx.latest(CompanyProfile)
        if profile is None:
            return Result.missing("company profile")
        stage, reason = decide_stage(profile)
        branches = {
            "operating": ["position"],
            "new_line": ["position", "scenario"],
            "plan_only": ["scenario"],
        }[stage]
        label = ctx.config.get("intake", "stages", stage, "label")
        reasons = [reason] + ([f"stated stage was {profile.stage}"] if profile.stage != stage else [])
        return Result.of([StageDecision(stage=stage, report_label=label, reasons=reasons, active_branches=branches)])
