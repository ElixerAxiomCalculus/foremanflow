from __future__ import annotations

from typing import Any

from app.analysis.m16_frontier.adjudicator import LABELS
from app.assurance.m21_interpretation.finance_interpreter import as_good
from app.contracts import AnalysisResult, ChartSpec, ControlNote, PanelSnapshot, Peer, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.nlp.formatting import render

Rows = list[dict[str, Any]]


def peer_table(group: AnalysisResult, peers: dict[str, Peer], mix: dict[str, float]) -> Rows:
    """Peers with votes, weight in the mix and the evidence that let them in."""
    leading, rows = set(group.values["leading_firms"]), []
    weights: dict[str, float] = {}
    for name, w in mix.items():
        firm = name.rsplit(" ", 1)[0]
        weights[firm] = weights.get(firm, 0.0) + w
    for firm in sorted({n.rsplit(" ", 1)[0] for n in group.values["votes"]}):
        peer = peers.get(firm)
        proof = next((e for e in peer.evidence if int(e.tier) <= 2), None) if peer else None
        rows.append(
            {
                "Firm": peer.name if peer else firm,
                "Size": {"leader": "large", "mid_tier": "medium"}.get(peer.role, peer.role) if peer else "unknown",
                "Leading group": "yes" if firm in leading else "no",
                "Weight in mix": render(weights.get(firm, 0.0), "share"),
                "Evidence": proof.quote[:160] if proof else "",
                "Source": proof.source_ref if proof else "",
            }
        )
    return sorted(rows, key=lambda r: (-float(r["Weight in mix"].rstrip("%")), r["Firm"]))


def metric_card(
    label: str, value: Any, style: str, unit: str, low: Any = None, high: Any = None, raw: Any = None
) -> Rows:
    row = {"label": label, "value": render(value, style, unit)}
    if low is not None and high is not None:
        row |= {"low": render(low, style, unit), "high": render(high, style, unit)}
    if raw is not None:
        row["raw"] = render(raw, style, unit)
    return [row]


def evidence_drawer(result: AnalysisResult) -> list[str]:
    """Records a reader can open behind a table or card."""
    return [result.id, *result.references]


def ratio_rows(result: AnalysisResult) -> Rows:
    kind = {"%": "percent", "days": "integer", "times": "ratio"}
    out = []
    for key, r in result.values["ratios"].items():
        style, band = kind[result.values["units"][key]], r["size_band"]
        tail = {"days": " days", "times": " times"}.get(result.values["units"][key], "")
        out.append(
            {
                "Ratio": result.values["labels"][key],
                "Company": render(r["value"], style) + tail,
                "Peer median": render(r["median"], style) + tail,
                "Percentile": render(r["percentile"], "integer"),
                "Percentile in size band": render(band["percentile"], "integer") if band else "too few firms",
                "Better when": {"low": "lower", "high": "higher"}.get(r["better"], "neither"),
            }
        )
    return out


def target_rows(result: AnalysisResult, labels: dict[str, Any], unit: str) -> Rows:
    row = result.values["company"][result.values["main"]]
    return [
        {
            "Input": labels[k]["label"],
            "Company": render(t - row["input_gaps"][k], "money", unit),
            "Peer target": render(t, "money", unit),
            "Difference": f"{render(row['input_gap_pct'].get(k, 0.0), 'percent')}",
        }
        for k, t in row["input_targets"].items()
    ]


def against_median(ranks: AnalysisResult | None, lines: dict[str, str], line: str | None) -> str:
    """The ratio of a cost beside its gap, and whether it is as good as the middle of the peers."""
    ratio = ranks.values["ratios"].get(lines.get(line or "", "")) if ranks else None
    if ranks is None or ratio is None:
        return "no ratio"
    key = lines[line or ""]
    style = {"%": "percent", "days": "integer"}.get(ranks.values["units"][key], "ratio")
    word = "as good or better" if as_good(ratio) else "weaker"
    return f"{word}: {render(ratio['value'], style)} against {render(ratio['median'], style)}"


def lever_rows(result: AnalysisResult, unit: str, ranks: AnalysisResult | None, lines: dict[str, str]) -> Rows:
    """One row for each gap; the certainty belongs to the gap, not to the places."""
    out = []
    for r in result.values["levers"]:
        if r["type"] == "cost":
            size = render(r["value"], "money", unit) + (" of capital, once" if r["kind"] == "capital" else " a year")
            size += f" (raw {render(r['raw'], 'money', unit)})"
        elif r["type"] == "scale":
            size = render(r["loss"], "share") + " scale loss"
        else:
            size = f"level {r['levels'][0]} against {r['levels'][1]}"
        name = {"cost": r.get("label", "")[:1].upper() + r.get("label", "")[1:], "scale": "Scale"}.get(r["type"])
        out.append(
            {
                "Rank": r["rank"],
                "Gap": name or "Technology",
                "Size": size,
                "Ratio against the peer median": against_median(ranks, lines, r.get("gap")),
                "Certainty of the gap": r["certainty"],
                "Places to look": r["text"],
            }
        )
    return out


def model_rows(result: AnalysisResult) -> Rows:
    v = result.values
    rows = [
        {
            "Model": LABELS[m],
            "Votes": "yes",
            "Raw company score": render(v["company"]["scores"][m], "ratio")
            if v["company"]["scores"].get(m) is not None
            else "none",
            "Cut for the top group": render(v["cuts"][m], "ratio"),
        }
        for m in v["voters"]
    ]
    rows += [
        {"Model": LABELS[m], "Votes": f"no: {why}", "Raw company score": "none", "Cut for the top group": "none"}
        for m, why in v["silent"].items()
    ]
    return rows


class TableCardBuilder(BaseAgent):
    manifest = manifest(
        "M23.3", "Table and Card Builder", "worker", "ControlNote AnalysisResult PanelSnapshot Peer", "ChartSpec"
    )
    sub_agents = {"Peer table": peer_table, "Metric card": metric_card, "Evidence drawer": evidence_drawer}

    async def run(self, task: Task, ctx: Context) -> Result:
        plans = [n for n in ctx.read(ControlNote) if n.topic == "chart_plan"]
        if not plans:
            return Result.missing("chart plan")
        found = {r.topic: r for r in ctx.read(AnalysisResult)}
        snapshot, peers = ctx.latest(PanelSnapshot), {p.firm_id: p for p in ctx.read(Peer)}
        unit = snapshot.unit if snapshot else ctx.config.get("variables", "canonical_unit")
        labels = ctx.config.load("variables")["variables"]
        env, unc, scen = found.get("envelopment"), found.get("uncertainty"), found.get("scenarios")
        main = env.values["main"] if env else None
        row = env.values["company"].get(main, {}) if env and main else {}
        plan = scen.values["scenarios"].get(scen.values["main"], {}) if scen and scen.values["main"] else {}
        bounds = unc.intervals.get("company", (None, None)) if unc else (None, None)
        ratios = ctx.config.load("ratios")["ratios"]
        lines = {r["line"]: k for k, r in ratios.items() if r.get("line")}
        rows: dict[str, Rows] = {}
        if row.get("theta") is not None:
            if unc and bounds[0] is not None:
                corrected = unc.values["company"]["corrected"]
                rows["score_card"] = metric_card("Cost score", corrected, "ratio", unit, *bounds, raw=row["theta"])
            else:
                rows["score_card"] = metric_card("Raw cost score", row["theta"], "ratio", unit)
        if plan.get("ceiling") is not None:
            rows["ceiling_card"] = metric_card(
                "Sales best practice reaches with these inputs", plan["ceiling"], "money", unit
            )
        if group := found.get("leading_group"):
            rows["peer_table"] = peer_table(group, peers, row.get("peers") or {})
            rows["model_table"] = model_rows(group)
        if env and row.get("input_targets"):
            rows["target_table"] = target_rows(env, labels, unit)
        if ranks := found.get("percentiles"):
            rows["ratio_table"] = ratio_rows(ranks)
        if levers := found.get("levers"):
            rows["lever_table"] = lever_rows(levers, unit, ranks, lines)
        out: list[Record] = []
        for item in [i for i in plans[-1].values["charts"] if i["kind"] != "chart" and rows.get(i["id"])]:
            out.append(
                ChartSpec(
                    chart=item["kind"],
                    title=item["title"],
                    spec={},
                    data=rows[item["id"]],
                    alt=item["question"],
                    references=evidence_drawer(found[item["needs"]]),
                    section=item["section"],
                )
            )
        return Result.of(out)
