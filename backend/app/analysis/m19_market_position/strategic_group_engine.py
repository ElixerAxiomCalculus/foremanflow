from __future__ import annotations

from typing import Any

import numpy as np
from sklearn.metrics import adjusted_rand_score
from sklearn.mixture import GaussianMixture
from sklearn.preprocessing import StandardScaler

from app.analysis.panel import PANEL_READS, load_panel
from app.contracts import AnalysisResult, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def features(sales: float, inputs: dict[str, float]) -> list[float]:
    """Size and the use of each input per rupee of sales, in logs."""
    return [float(np.log(sales)), *(float(np.log(v / sales)) for v in inputs.values())]


def clusters(rows: np.ndarray, rule: dict[str, Any], seed: int) -> dict[str, Any]:
    """Mixture with the lowest BIC, and how often resampled firms give the same groups."""
    most = max(1, min(rule["max"], len(rows) // rule["firms_per_group"]))
    fits = {
        k: GaussianMixture(k, covariance_type="diag", n_init=5, reg_covar=1e-2, random_state=seed).fit(rows)
        for k in range(1, most + 1)
    }
    bic = {k: float(m.bic(rows)) for k, m in fits.items()}
    best = min(bic, key=lambda k: bic[k])
    model, labels = fits[best], fits[best].predict(rows)
    agreement = []
    rng = np.random.default_rng(seed)
    for _ in range(rule["resamples"] if best > 1 else 0):
        pick = rng.integers(0, len(rows), len(rows))
        if len(np.unique(pick)) <= best:
            continue
        other = GaussianMixture(best, covariance_type="diag", reg_covar=1e-2, random_state=seed).fit(rows[pick])
        agreement.append(adjusted_rand_score(labels, other.predict(rows)))
    return {
        "labels": labels.tolist(),
        "means": model.means_.tolist(),
        "bic": bic,
        "stability": float(np.mean(agreement)) if agreement else None,
    }


def group_labels(means: np.ndarray, inputs: list[str]) -> list[str]:
    """Plain names: size first, then the input that stands out most."""
    if len(means) == 1:
        return ["one group of similar firms"]
    order = np.argsort(np.argsort(means[:, 0]))
    sizes = ["smaller", *(["middle"] * (len(means) - 2)), "larger"]
    out = []
    for i, m in enumerate(means):
        top = int(np.argmax(np.abs(m[1:])))
        side = "high" if m[1 + top] > 0 else "low"
        out.append(f"{sizes[order[i]]} firms, {side} {inputs[top].replace('_', ' ')} per rupee of sales")
    return out


def distance_to_next(point: np.ndarray, means: np.ndarray) -> dict[str, Any]:
    """Own group is the nearest centre; the second gives the distance to the next group."""
    far = np.linalg.norm(means - point, axis=1)
    order = np.argsort(far)
    return {
        "group": int(order[0]),
        "distance": float(far[order[0]]),
        "next_group": int(order[1]) if len(order) > 1 else None,
        "distance_to_next": float(far[order[1]]) if len(order) > 1 else None,
    }


class StrategicGroupEngine(BaseAgent):
    manifest = manifest("M19.2", "Strategic Group Engine", "engine", PANEL_READS, "AnalysisResult", timeout_s=300)
    sub_agents = {"Clustering": clusters, "Group labels": group_labels, "Distance to next group": distance_to_next}

    async def run(self, task: Task, ctx: Context) -> Result:
        panel, rule = load_panel(ctx), ctx.config.get("analysis", "market", "groups")
        latest: dict[str, int] = {}
        if panel is not None:
            for i in sorted(range(len(panel.firms)), key=lambda i: panel.years[i]):
                if (panel.X[i] > 0).all() and panel.Y[i, 0] > 0:
                    latest[panel.firms[i]] = i
        if panel is None or len(latest) < 2 * rule["firms_per_group"]:
            return Result.missing("enough peers to look for groups")
        firms = sorted(latest)
        raw = np.array(
            [features(panel.Y[latest[f], 0], dict(zip(panel.inputs, panel.X[latest[f]], strict=True))) for f in firms]
        )
        scale = StandardScaler().fit(raw)
        found = await ctx.compute(clusters, scale.transform(raw), rule, ctx.seed)
        means = np.array(found["means"])
        names = group_labels(means, panel.inputs)
        main, company = panel.main(), None
        if main and (point := panel.point(main[0])) and (point[0] > 0).all() and point[1][0] > 0:
            own = scale.transform([features(point[1][0], dict(zip(panel.inputs, point[0], strict=True)))])[0]
            company = distance_to_next(own, means)
        members: dict[str, list[str]] = {str(i): [] for i in range(len(means))}
        for firm, label in zip(firms, found["labels"], strict=True):
            members[str(label)].append(firm)
        values = {
            "groups": [{"id": i, "label": n, "firms": members[str(i)]} for i, n in enumerate(names)],
            "company": company,
            "bic": {str(k): v for k, v in found["bic"].items()},
            "stability": found["stability"],
        }
        warnings = []
        if len(means) == 1:
            warnings.append("The peers form one group; no split fits the figures better.")
        elif (found["stability"] or 0) < rule["stable"]:
            warnings.append("The groups change when firms are resampled, so read them as a rough guide.")
        return Result.of(
            [
                AnalysisResult(
                    module="M19",
                    agent_id="M19.2",
                    topic="strategic_groups",
                    snapshot_id=panel.snapshot.snapshot_id,
                    seed=ctx.seed,
                    values=values,
                    warnings=warnings,
                    references=[panel.snapshot.id],
                )
            ]
        )
