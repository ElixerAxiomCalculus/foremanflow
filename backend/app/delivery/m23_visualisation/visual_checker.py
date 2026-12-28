from __future__ import annotations

import asyncio
import io
import json
import math
import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any
from xml.etree import ElementTree

import vl_convert
from PIL import Image, ImageColor, ImageFont

from app.contracts import ChartSpec, Problem, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context

SVG = "{http://www.w3.org/2000/svg}"
Matrix = tuple[float, float, float, float, float, float]
Point = tuple[float, float]
FROM_ZERO = ("bar", "area")


@dataclass
class Label:
    """A drawn text with its corners in picture coordinates."""

    text: str
    colour: str
    corners: list[Point]


def join(a: Matrix, b: Matrix) -> Matrix:
    return (
        a[0] * b[0] + a[2] * b[1],
        a[1] * b[0] + a[3] * b[1],
        a[0] * b[2] + a[2] * b[3],
        a[1] * b[2] + a[3] * b[3],
        a[0] * b[4] + a[2] * b[5] + a[4],
        a[1] * b[4] + a[3] * b[5] + a[5],
    )


def transform(text: str) -> Matrix:
    out: Matrix = (1, 0, 0, 1, 0, 0)
    for name, inside in re.findall(r"(\w+)\(([^)]*)\)", text):
        v = [float(n) for n in re.split(r"[ ,]+", inside.strip())]
        if name == "translate":
            out = join(out, (1, 0, 0, 1, v[0], v[1] if len(v) > 1 else 0))
        elif name == "rotate":
            c, s = math.cos(math.radians(v[0])), math.sin(math.radians(v[0]))
            out = join(out, (c, s, -s, c, 0, 0))
        elif name == "matrix":
            out = join(out, (v[0], v[1], v[2], v[3], v[4], v[5]))
    return out


def labels_of(svg: str) -> list[Label]:
    """Every visible text of the drawing."""
    out: list[Label] = []

    def walk(node: ElementTree.Element, at: Matrix) -> None:
        here = join(at, transform(node.get("transform", "")))
        if node.tag == f"{SVG}text" and node.text and node.text.strip() and node.get("opacity") != "0":
            size = float(re.sub(r"[^\d.]", "", node.get("font-size", "11")))
            wide = ImageFont.load_default(size).getlength(node.text)
            left = {"middle": -wide / 2, "end": -wide}.get(node.get("text-anchor", "start"), 0.0)
            box = [(left, -0.75 * size), (left + wide, -0.75 * size), (left + wide, 0.2 * size), (left, 0.2 * size)]
            corners = [(here[0] * x + here[2] * y + here[4], here[1] * x + here[3] * y + here[5]) for x, y in box]
            out.append(Label(node.text, node.get("fill", "#000000"), corners))
        for child in node:
            walk(child, here)

    walk(ElementTree.fromstring(svg), (1, 0, 0, 1, 0, 0))
    return out


def apart(a: list[Point], b: list[Point], gap: float) -> bool:
    """Separating-axis test for two turned boxes."""
    for box in (a, b):
        for i in range(2):
            dx, dy = box[i + 1][0] - box[i][0], box[i + 1][1] - box[i][1]
            length = math.hypot(dx, dy) or 1.0
            one = [(x * dx + y * dy) / length for x, y in a]
            two = [(x * dx + y * dy) / length for x, y in b]
            if max(one) + gap <= min(two) or max(two) + gap <= min(one):
                return True
    return False


def label_overlap(labels: list[Label], gap: float) -> list[str]:
    return [
        f"labels '{a.text[:30]}' and '{b.text[:30]}' overlap"
        for i, a in enumerate(labels)
        for b in labels[i + 1 :]
        if not apart(a.corners, b.corners, gap)
    ]


def luminance(colour: str) -> float:
    parts = [v / 255 for v in ImageColor.getrgb(colour)[:3]]
    line = [p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts]
    return 0.2126 * line[0] + 0.7152 * line[1] + 0.0722 * line[2]


def contrast(one: str, two: str) -> float:
    """WCAG contrast ratio of two colours."""
    a, b = sorted((luminance(one), luminance(two)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def parts_of(spec: dict[str, Any]) -> Iterator[tuple[str, dict[str, Any], dict[str, Any]]]:
    """Mark type, mark settings and encoding of every layer."""
    if "mark" in spec:
        mark = spec["mark"] if isinstance(spec["mark"], dict) else {"type": spec["mark"]}
        yield mark["type"], mark, spec.get("encoding", {})
    for layer in spec.get("layer", []):
        yield from parts_of({**layer, "encoding": spec.get("encoding", {}) | layer.get("encoding", {})})


def mark_colours(spec: dict[str, Any]) -> set[str]:
    """Colours that carry meaning alone; a stepped scale has its value printed in the cell."""
    found: set[str] = set()
    for kind, mark, encoding in parts_of(spec):
        colour = encoding.get("color", {})
        if kind == "text":
            continue
        if colour.get("type") == "nominal":
            found |= set(colour.get("scale", {}).get("range", []))
        elif not colour and "color" in mark:
            found.add(mark["color"])
    return found


def colour_contrast(spec: dict[str, Any], labels: list[Label], picture: Image.Image, rule: dict[str, Any]) -> list[str]:
    ground = spec.get("background") or "#ffffff"
    out = [
        f"mark colour {c} is too close to the background"
        for c in sorted(mark_colours(spec))
        if contrast(c, ground) < rule["min_contrast"]
    ]
    for label in labels:
        xs, ys = [p[0] for p in label.corners], [p[1] for p in label.corners]
        box = (max(0, int(min(xs))), max(0, int(min(ys))), math.ceil(max(xs)), math.ceil(max(ys)))
        crowd = picture.crop(box).convert("RGB").getcolors(1 << 20) or []
        behind: Any = max(crowd)[1] if crowd else (255, 255, 255)
        if contrast(label.colour, "#" + bytes(behind).hex()) < rule["text_contrast"]:
            out.append(f"text '{label.text[:30]}' is hard to read")
    return out


def axis_honesty(spec: dict[str, Any]) -> list[str]:
    """Bars start at zero, axes say what they show, and there is one scale for each direction."""
    out = []
    if "independent" in spec.get("resolve", {}).get("scale", {}).values():
        out.append("two scales share one direction")
    for kind, _, encoding in parts_of(spec):
        for side in ("x", "y"):
            channel = encoding.get(side, {})
            if channel.get("type") != "quantitative":
                continue
            scale = channel.get("scale") or {}
            low = min([v for v in scale.get("domain", [0]) if isinstance(v, int | float)] or [0])
            if kind in FROM_ZERO and (scale.get("zero") is False or low > 0):
                out.append(f"the {side} axis of a {kind} chart does not start at zero")
            if kind in FROM_ZERO and not channel.get("title"):
                out.append(f"the {side} axis has no title")
    return out


def faults(spec: dict[str, Any], rule: dict[str, Any]) -> list[str]:
    text = json.dumps(spec)
    labels = labels_of(vl_convert.vegalite_to_svg(text))
    picture = Image.open(io.BytesIO(vl_convert.vegalite_to_png(text, scale=1, ppi=72)))
    return [
        *axis_honesty(spec),
        *colour_contrast(spec, labels, picture, rule),
        *label_overlap(labels, rule["label_gap_px"]),
    ]


class VisualChecker(BaseAgent):
    manifest = manifest("M23.4", "Visual Checker", "worker", "ChartSpec", "ChartSpec")
    sub_agents = {"Label overlap": label_overlap, "Colour contrast": colour_contrast, "Axis honesty": axis_honesty}

    async def run(self, task: Task, ctx: Context) -> Result:
        charts = [c for c in ctx.read(ChartSpec) if c.spec and not c.fallback_table]
        if not charts:
            return Result.missing("charts")
        rule = ctx.config.get("rules/charts", "checks")
        out: list[Record] = []
        problems = []
        for chart in charts:
            try:
                found = await asyncio.to_thread(faults, chart.spec, rule)
            except (ValueError, KeyError, ElementTree.ParseError) as error:
                found = [f"the chart cannot be drawn: {type(error).__name__}"]
            if found:
                out.append(chart.revise(fallback_table=True, checks=found))
                problems.append(Problem(code="chart_as_table", message="; ".join(found)[:400], subject=chart.chart))
        return Result.of(out, problems)
