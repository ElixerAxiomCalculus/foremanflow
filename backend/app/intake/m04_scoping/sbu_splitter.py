from __future__ import annotations

from app.contracts import CompanyProfile, IndustryScope, Problem, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.nlp.quantities import convert_money


def detect_segments(profile: CompanyProfile, unit: str) -> dict[str, float]:
    """Sales of each segment the company states, latest year."""
    rows = [f for f in profile.figures if f.field_id.startswith("segment_sales:") and f.status == "actual"]
    if not rows:
        return {}
    last = max(f.period for f in rows)
    out = {}
    for f in rows:
        if f.period == last:
            try:
                out[f.field_id.split(":", 1)[1]] = float(convert_money(f.value, f.unit, unit))
            except ValueError:
                continue
    return out


def shared_costs(segments: dict[str, float]) -> list[str]:
    """Costs that segment notes do not split; they follow the sales share."""
    if len(segments) < 2:
        return []
    return [f"{c} is split by sales share" for c in ("employee cost", "net fixed assets", "power and fuel")]


def define_unit(segments: dict[str, float]) -> str:
    return "segment-year" if len(segments) > 1 else "firm-year"


class SbuSplitter(BaseAgent):
    manifest = manifest("M04.3", "SBU Splitter", "worker", "CompanyProfile IndustryScope", "IndustryScope")
    sub_agents = {"Segment detector": detect_segments, "Shared-cost flagger": shared_costs, "DMU definer": define_unit}

    async def run(self, task: Task, ctx: Context) -> Result:
        profile, scope = ctx.profile(), ctx.latest(IndustryScope)
        if profile is None or scope is None:
            return Result.missing("company profile and scope")
        segments = detect_segments(profile, ctx.config.get("variables", "canonical_unit"))
        problems = []
        if not segments and len(profile.products) > 1:
            problems.append(
                Problem(
                    code="one_unit", message="Several products but no segment sales; the firm is treated as one unit"
                )
            )
        changed = scope.revise(segments=segments, shared_cost_flags=shared_costs(segments), dmu=define_unit(segments))
        return Result.of([changed], problems)
