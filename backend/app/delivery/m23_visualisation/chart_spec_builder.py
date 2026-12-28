from __future__ import annotations

from typing import Any

import altair as alt

from app.contracts import AnalysisResult, ChartSpec, ControlNote, PanelSnapshot, Peer, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.delivery.m23_visualisation.chart_data import (
    Rows,
    bridge_rows,
    frontier_rows,
    heatmap_rows,
    map_rows,
    sweep_rows,
    value_rows,
)

Style = dict[str, Any]


def finish(chart: Any, title: str, style: Style, height: Any = 300) -> dict[str, Any]:
    """Shared size, type and quiet axes."""
    c = style["colours"]
    done = (
        chart.properties(width=style["width"], height=height, title=title, background=c["surface"])
        .configure_view(stroke=None)
        .configure_axis(
            gridColor=c["grid"],
            domainColor=c["grid"],
            tickColor=c["grid"],
            labelColor=c["soft"],
            titleColor=c["soft"],
            labelLimit=220,
        )
        .configure_title(color=c["ink"], anchor="start", fontSize=14)
        .configure_legend(labelColor=c["soft"], titleColor=c["soft"], orient="top", title=None)
    )
    return dict(done.to_dict())


def frontier_plot(rows: Rows, title: str, unit: str, style: Style) -> dict[str, Any]:
    c = style["colours"]
    scale = alt.Scale(domain=["Other peers", "Leading peers", "Company"], range=[c["peer"], c["leading"], c["company"]])
    shape = alt.Scale(domain=["Other peers", "Leading peers", "Company"], range=["circle", "triangle-up", "diamond"])
    base = alt.Chart(alt.Data(values=rows)).encode(
        x=alt.X("inputs:Q", title=f"Total inputs ({unit})"),
        y=alt.Y("sales:Q", title=f"Net sales ({unit})"),
        color=alt.Color("group:N", scale=scale),
        shape=alt.Shape("group:N", scale=shape),
        tooltip=["name:N", alt.Tooltip("inputs:Q", format=",.1f"), alt.Tooltip("sales:Q", format=",.1f"), "group:N"],
    )
    points = base.mark_point(size=80, filled=True, opacity=1, stroke=c["surface"], strokeWidth=1)
    label = (
        base.transform_filter("datum.group == 'Company'")
        .mark_text(dy=-14, align="center", color=c["ink"], fontWeight="bold")
        .encode(text="name:N", color=alt.value(c["ink"]), shape=alt.Undefined)
    )
    return finish(points + label, title, style)


def cost_bridge(rows: Rows, title: str, unit: str, style: Style) -> dict[str, Any]:
    c, order = style["colours"], [r["label"] for r in rows]
    scale = alt.Scale(domain=["Above peers", "Below peers", "Total"], range=[c["worse"], c["better"], c["muted"]])
    base = alt.Chart(alt.Data(values=rows)).encode(y=alt.Y("label:N", sort=order, title=None))
    bars = base.mark_bar(size=20, cornerRadius=2).encode(
        x=alt.X("start:Q", title="Inputs for each rupee of sales", axis=alt.Axis(tickCount=6)),
        x2="end:Q",
        color=alt.Color("side:N", scale=scale),
        tooltip=["label:N", alt.Tooltip("gap:Q", format="+.3f")],
    )
    text = (
        base.mark_text(align="left", dx=6, color=c["ink"])
        .transform_calculate(tip="max(datum.start, datum.end)")
        .encode(x="tip:Q", text=alt.Text("gap:Q", format=".3f"))
    )
    return finish(bars + text, title, style, alt.Step(34))


def gap_values(rows: Rows, title: str, unit: str, style: Style) -> dict[str, Any]:
    c, order = style["colours"], [r["label"] for r in rows]
    scale = alt.Scale(domain=["Yearly cost", "One-time capital"], range=[c["peer"], c["company"]])
    base = alt.Chart(alt.Data(values=rows)).encode(y=alt.Y("label:N", sort=order, title=None))
    bars = base.mark_bar(size=20, cornerRadiusEnd=4).encode(
        x=alt.X(
            "value:Q",
            title=f"Bias-corrected value of the gap ({unit}); line shows its range",
            axis=alt.Axis(tickCount=6),
        ),
        color=alt.Color("kind:N", scale=scale),
        tooltip=[
            "label:N",
            alt.Tooltip("value:Q", format=",.2f"),
            alt.Tooltip("raw:Q", format=",.2f"),
            alt.Tooltip("low:Q", format=",.2f"),
            alt.Tooltip("high:Q", format=",.2f"),
        ],
    )
    layers = bars
    if any(r["low"] is not None for r in rows):
        layers = bars + base.mark_rule(strokeWidth=2, color=c["ink"]).encode(x="low:Q", x2="high:Q")
    return finish(layers, title, style, alt.Step(34))


def technology_heatmap(rows: Rows, title: str, unit: str, style: Style) -> dict[str, Any]:
    c, firms = style["colours"], list(dict.fromkeys(r["firm"] for r in rows))
    base = alt.Chart(alt.Data(values=rows)).encode(
        x=alt.X("firm:N", sort=firms, title=None, axis=alt.Axis(labelAngle=-30, labelLimit=140)),
        y=alt.Y("capability:N", title=None, sort=list(dict.fromkeys(r["capability"] for r in rows))),
    )
    cells = base.mark_rect(stroke=c["surface"], strokeWidth=2).encode(
        color=alt.condition(
            "isValid(datum.level)",
            alt.Color(
                "level:O",
                scale=alt.Scale(domain=[0, 1, 2, 3, 4], range=style["ramp"]),
                legend=alt.Legend(title="Level"),
            ),
            alt.value("#efefef"),
        ),
        tooltip=["firm:N", "capability:N", "text:N"],
    )
    text = base.mark_text().encode(
        text="text:N", color=alt.condition("datum.level >= 3", alt.value("#ffffff"), alt.value(c["ink"]))
    )
    return finish(cells + text, title, style, alt.Step(30))


def technology_map(rows: Rows, title: str, unit: str, style: Style) -> dict[str, Any]:
    c = style["colours"]
    for r in rows:
        r["group"] = "Company" if r["firm"] == "company" else "Peers"
    scale = alt.Scale(domain=["Peers", "Company"], range=[c["peer"], c["company"]])
    base = alt.Chart(alt.Data(values=rows)).encode(
        y=alt.Y("score:Q", title="Raw cost score", scale=alt.Scale(zero=False)), color=alt.Color("group:N", scale=scale)
    )
    ranges = base.mark_rule(strokeWidth=2).encode(
        x=alt.X("low:Q", title="Technology maturity (range)", scale=alt.Scale(domain=[0, 1])), x2="high:Q"
    )
    dots = base.mark_point(size=80, filled=True, opacity=1).encode(
        x="low:Q", tooltip=["name:N", "score:Q", "low:Q", "high:Q"]
    )
    return finish(ranges + dots, title, style)


def plan_sweep(rows: Rows, title: str, unit: str, style: Style) -> dict[str, Any]:
    c = style["colours"]
    line = (
        alt.Chart(alt.Data(values=rows))
        .mark_line(strokeWidth=2, color=c["peer"], point=alt.OverlayMarkDef(size=64, filled=True, color=c["peer"]))
        .encode(
            x=alt.X("sales:Q", title=f"Net sales with the same inputs ({unit})", scale=alt.Scale(zero=False)),
            y=alt.Y("score:Q", title="Raw cost score", scale=alt.Scale(zero=False)),
            tooltip=[alt.Tooltip("sales:Q", format=",.1f"), alt.Tooltip("score:Q", format=".2f")],
        )
    )
    mark = alt.Chart(alt.Data(values=[{"level": 1, "text": "Best observed practice, 1.00"}]))
    rule = mark.mark_rule(strokeDash=[6, 4], strokeWidth=1.5, color=c["soft"]).encode(y="level:Q")
    text = mark.mark_text(align="left", dy=-8, color=c["soft"]).encode(y="level:Q", x=alt.value(4), text="text:N")
    return finish(rule + line + text, title, style)


BUILDERS = {
    "frontier_plot": frontier_plot,
    "cost_bridge": cost_bridge,
    "gap_values": gap_values,
    "capability_heatmap": technology_heatmap,
    "technology_map": technology_map,
    "plan_sweep": plan_sweep,
}
ALT = {
    "frontier_plot": "Scatter of net sales against total inputs for each peer year, with the company marked.",
    "cost_bridge": "Steps from the peer mix's inputs for each rupee of sales to the company's, one bar for each line.",
    "gap_values": "Bars with the money value of each gap and a line for its range.",
    "capability_heatmap": "Grid of capability levels by firm; a question sign means there is no evidence.",
    "technology_map": "Raw cost score of each firm against its range of technology maturity. Association only.",
    "plan_sweep": "Line of the raw cost score at rising sales with unchanged inputs, with best practice marked.",
}


class ChartSpecBuilder(BaseAgent):
    manifest = manifest(
        "M23.2", "Chart Spec Builder", "worker", "ControlNote AnalysisResult PanelSnapshot Peer", "ChartSpec"
    )
    sub_agents = {"Frontier plot": frontier_plot, "Cost bridge": cost_bridge, "Technology heatmap": technology_heatmap}

    async def run(self, task: Task, ctx: Context) -> Result:
        plans = [n for n in ctx.read(ControlNote) if n.topic == "chart_plan"]
        if not plans:
            return Result.missing("chart plan")
        style, snapshot = ctx.config.load("rules/charts"), ctx.latest(PanelSnapshot)
        found = {r.topic: r for r in ctx.read(AnalysisResult)}
        names = {p.firm_id: p.name for p in ctx.read(Peer)}
        unit = snapshot.unit if snapshot else ctx.config.get("variables", "canonical_unit")
        out: list[Record] = []
        for item in [i for i in plans[-1].values["charts"] if i["kind"] == "chart"]:
            result, key = found[item["needs"]], item["id"]
            makers: dict[str, Any] = {
                "cost_bridge": lambda r: bridge_rows(r),
                "gap_values": lambda r: value_rows(r),
                "plan_sweep": lambda r: sweep_rows(r),
                "capability_heatmap": lambda r: heatmap_rows(r, names),
                "technology_map": lambda r: map_rows(r, names),
                "frontier_plot": lambda r: (
                    frontier_rows(r, snapshot, found.get("leading_group"), names) if snapshot else []
                ),
            }
            rows = makers[key](result)
            spec = {} if item["as_table"] else BUILDERS[key](rows, item["title"], unit, style)
            out.append(
                ChartSpec(
                    chart=key,
                    title=item["title"],
                    spec=spec,
                    data=rows,
                    alt=ALT[key],
                    references=[result.id],
                    section=item["section"],
                    fallback_table=item["as_table"],
                )
            )
        return Result.of(out)
