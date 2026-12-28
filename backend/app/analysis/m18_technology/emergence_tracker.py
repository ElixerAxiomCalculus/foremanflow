from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

import numpy as np
import ruptures
from scipy.optimize import OptimizeWarning, curve_fit
from scipy.stats import t as student

from app.contracts import AnalysisResult, Fact, Result, Task, Taxonomy
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def logistic(t: np.ndarray, ceiling: float, rate: float, middle: float) -> np.ndarray:
    return ceiling / (1 + np.exp(-rate * (t - middle)))


def fit_curve(years: list[int], counts: list[float]) -> dict[str, Any] | None:
    """Equation 10: ceiling, speed and turning year with 95 percent intervals."""
    t, n = np.array(years, float) - years[0], np.array(counts, float)
    top = float(n.max())
    if len(n) < 6 or top <= 0:
        return None
    best = None
    for middle in (t[-1] * 0.5, t[-1], t[-1] * 1.5):
        try:
            p, cov = curve_fit(
                logistic, t, n, p0=(top * 1.2, 0.5, middle), bounds=([0, 1e-3, -t[-1]], [top * 100, 5, 4 * t[-1]])
            )
        except (RuntimeError, ValueError, OptimizeWarning):
            continue
        loss = float(np.sum((logistic(t, *p) - n) ** 2))
        if best is None or loss < best[0]:
            best = (loss, p, cov)
    if best is None or not np.isfinite(best[2]).all():
        return None
    loss, p, cov = best
    width = student.ppf(0.975, len(n) - 3) * np.sqrt(np.diag(cov))
    spread = float(np.sum((n - n.mean()) ** 2))
    return {
        "ceiling": float(p[0]),
        "ceiling_range": [max(top, float(p[0] - width[0])), float(p[0] + width[0])],
        "rate": float(p[1]),
        "middle_year": years[0] + float(p[2]),
        "level": float(logistic(t[-1:], *p)[0]),
        "r2": 1 - loss / spread if spread else 1.0,
    }


def growth(years: list[int], counts: list[float]) -> dict[str, Any]:
    """Yearly growth over the last five years and the years where the pace changes."""
    n = np.array(counts, float)
    last = n[-6:]
    rate = float((last[-1] / last[0]) ** (1 / (len(last) - 1)) - 1) if len(last) > 1 and last[0] > 0 else None
    breaks: list[int] = []
    if len(n) >= 8 and n.std() > 0:
        found = ruptures.Pelt(model="l2", min_size=3).fit(n / n.std()).predict(pen=2 * np.log(len(n)))
        breaks = [years[i] for i in found[:-1]]
    return {"yearly_growth": rate, "change_years": breaks}


def stage(fit: dict[str, Any] | None, table: dict[str, float]) -> str:
    """Emerging, growing or mature; unclear when the interval allows more than one."""
    if fit is None or fit["r2"] < table["least_fit"]:
        return "unclear"

    def name(ceiling: float) -> str:
        share = fit["level"] / ceiling
        return "emerging" if share < table["emerging"] else ("growing" if share <= table["mature"] else "mature")

    names = {name(c) for c in (fit["ceiling"], *fit["ceiling_range"])}
    return names.pop() if len(names) == 1 else "unclear"


def yearly_series(facts: list[Fact], capabilities: list[dict[str, Any]], last_full_year: int) -> dict[str, Any]:
    """Counts a year of each paper search and of patents per capability."""
    out: dict[str, Any] = {}
    for f in facts:
        if f.topic == "papers" and f.values.get("counts"):
            rows = {int(y): float(n) for y, n in f.values["counts"].items()}
            out[f"papers: {f.subject}"] = (filled(rows, last_full_year), [f.id])
    groups: dict[str, dict[str, Fact]] = defaultdict(dict)
    # Yearly counts of a portfolio that was read only in part would show a false trend.
    partial = {f.firm_id for f in facts if f.topic == "patent_profile" and f.values.get("complete") is False}
    for f in [f for f in facts if f.firm_id not in partial]:
        for c in capabilities:
            if f.topic == "patent" and f.dated and any(k[:4] in c.get("cpc", []) for k in f.values.get("classes", [])):
                groups[c["name"]].setdefault(f.values.get("family", f.id), f)
    for name, found in groups.items():
        years = Counter(f.dated.year for f in found.values() if f.dated)
        rows = {y: float(n) for y, n in years.items()}
        out[f"patents: {name}"] = (filled(rows, last_full_year), [f.id for f in found.values()][:50])
    return out


def filled(rows: dict[int, float], last: int) -> dict[int, float]:
    """A year without a hit counts as zero."""
    known = [y for y in rows if y <= last]
    return {y: rows.get(y, 0.0) for y in range(min(known), last + 1)} if known else {}


class EmergenceTracker(BaseAgent):
    manifest = manifest("M18.4", "Emergence Tracker", "engine", "Fact Taxonomy", "AnalysisResult")
    sub_agents = {"S-curve fit": fit_curve, "Patent and paper growth": growth, "Stage label": stage}

    async def run(self, task: Task, ctx: Context) -> Result:
        taxonomy = ctx.latest(Taxonomy)
        listed: list[dict[str, Any]] = [c for c in taxonomy.capabilities if not c.get("proposed")] if taxonomy else []
        series = yearly_series(ctx.read(Fact), listed, ctx.clock.today().year - 1)
        table = ctx.config.get("analysis", "stages")
        rows: dict[str, Any] = {}
        references: list[str] = []
        for name, (counts, sources) in sorted(series.items()):
            if len(counts) < table["min_years"]:
                continue
            years, numbers = list(counts), list(counts.values())
            fit = await ctx.compute(fit_curve, years, numbers)
            rows[name] = {
                "years": years,
                "counts": numbers,
                "fit": fit,
                **growth(years, numbers),
                "stage": stage(fit, table),
            }
            references += sources
        if not rows:
            return Result.missing("enough years of patents or papers")
        unclear = [k for k, v in rows.items() if v["stage"] == "unclear"]
        warnings = [f"The stage of {k} stays open: the curve does not fix a ceiling." for k in unclear]
        return Result.of(
            [
                AnalysisResult(
                    module="M18",
                    agent_id="M18.4",
                    topic="emergence",
                    seed=ctx.seed,
                    values={"series": rows},
                    warnings=warnings,
                    references=references,
                )
            ]
        )
