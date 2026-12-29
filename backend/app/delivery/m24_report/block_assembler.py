from __future__ import annotations

from collections import defaultdict
from typing import Any

from app.assurance.accepted import accepted
from app.contracts import (
    AnalysisResult,
    ChartSpec,
    Claim,
    IndustryScope,
    Paragraph,
    Record,
    ReportBlock,
    Result,
    StageDecision,
    Storyline,
    Task,
    Verdict,
)
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.domain.industry import is_bearings
from app.nlp.slots import fill

# The kinds of block whose statements a section does not say again.
REPEATS = {
    "position": ("text",),
    "peers": ("text",),
    "gaps": ("text",),
    "potential": ("text",),
    "confidence": ("caveat", "text"),
}


def typed_block(
    section: str, kind: Any, title: str, content: dict[str, Any], keys: list[str], brief: bool
) -> ReportBlock:
    depth: Any = "brief" if brief else "full"
    return ReportBlock(
        order=0, section=section, block_type=kind, title=title, content=content, claim_ids=keys, depth=depth
    )


def link_claims(claims: list[Claim]) -> list[dict[str, Any]]:
    """Every claim with the records behind it."""
    return [
        {
            "claim": c.key,
            "id": c.id,
            "text": c.rendered(),
            "type": c.claim_type,
            "certainty": c.certainty,
            "quotes": c.quotes,
            "references": c.references,
            "figures": [
                {"slot": n, "value": s.value, "record_id": s.record_id, "path": s.path} for n, s in c.slots.items()
            ],
        }
        for c in claims
    ]


def plain_rows(rows: list[dict[str, Any]], names: dict[str, str]) -> list[dict[str, Any]]:
    """Chart data shown as a table: reader's headings and two decimals."""

    def shown(key: str, value: Any) -> Any:
        if key == "level" and value is None:
            return "no evidence"
        return f"{value:.2f}" if isinstance(value, float) else value

    # The name replaces the id of the firm, and the level replaces its mark in the chart.
    return [
        {
            names.get(k, k): shown(k, v)
            for k, v in sorted(r.items(), key=lambda kv: kv[0] != "name")
            if not (k == "firm" and "name" in r) and not (k == "text" and "level" in r)
        }
        for r in rows
    ]


def ended(text: str) -> str:
    """Model wording sometimes lacks its full stop."""
    return text if text.rstrip().endswith((".", "!", "?")) else text.rstrip() + "."


def unsaid(paragraph: Paragraph, above: set[str]) -> Paragraph | None:
    """The sentences a reader has not just read."""
    left = [s for s in paragraph.sentences if not set(s.claim_keys) <= above]
    return paragraph.model_copy(update={"sentences": left}) if left else None


def stream_order(blocks: list[ReportBlock]) -> list[ReportBlock]:
    """Final numbering in the order the chat shows them."""
    return [b.model_copy(update={"order": i}) for i, b in enumerate(blocks, start=1)]


class BlockAssembler(BaseAgent):
    manifest = manifest(
        "M24.2",
        "Block Assembler",
        "worker",
        "Claim Verdict Paragraph ChartSpec Storyline StageDecision AnalysisResult IndustryScope",
        "ReportBlock",
    )
    sub_agents = {"Typed blocks": typed_block, "Claim links": link_claims, "Stream to chat": stream_order}

    async def run(self, task: Task, ctx: Context) -> Result:
        table = ctx.config.load("report")
        claims = accepted(ctx.read(Claim), ctx.read(Verdict))
        story, stage = ctx.latest(Storyline), ctx.latest(StageDecision)
        titles: dict[str, str] = table["sections"]
        order = story.section_order if story else [s for s in titles if s != "evidence"]
        paragraphs = [p for p in ctx.read(Paragraph) if p.status == "checked"]
        specs: dict[str, list[ChartSpec]] = defaultdict(list)
        rules = ctx.config.load("rules/charts")["charts"]
        places, ids = {c["title"]: i for i, c in enumerate(rules)}, {c["title"]: c["id"] for c in rules}
        for spec in sorted(ctx.read(ChartSpec), key=lambda s: (places.get(s.title, len(places)), s.title)):
            specs[spec.section].append(spec)
        label = stage.report_label if stage else "Position against peers"
        covered = is_bearings(ctx.latest(IndustryScope))
        blocks = [
            typed_block("position", "text", label, {"text": table["disclaimer"], "role": "label"}, [], True),
        ]
        for paragraph in [p for p in paragraphs if p.purpose == "brief"][-1:]:
            blocks.append(self._prose("position", "Brief", paragraph, claims, True))
        for section in order:
            # The brief stands right above the position, and the caveats above the confidence section.
            above = {k for b in blocks for k in b.claim_ids if section in REPEATS and b.block_type in REPEATS[section]}
            blocks += self._section(
                section, titles[section], claims, paragraphs, specs[section], ids, story, table, above, covered
            )
        self._link_fields(blocks, claims, {r.id: r for r in ctx.read(AnalysisResult)})
        blocks += [
            typed_block("confidence", "caveat", "Please note", {"text": n}, [], True) for n in self._standing(ctx)
        ]
        for reason, parts in ctx.without_models().items():
            named = "; ".join(p[:1].lower() + p[1:].rstrip(".") for p in parts)
            text = f"These parts ran without a model, because {reason}: {named}."
            blocks.append(typed_block("confidence", "caveat", "Parts without a model", {"text": text}, [], False))
        blocks.append(
            typed_block(
                "evidence",
                "evidence",
                titles["evidence"],
                {"claims": link_claims(claims)},
                [c.key for c in claims],
                False,
            )
        )
        out: list[Record] = [*stream_order(blocks)]
        return Result.of(out)

    def _standing(self, ctx: Context) -> list[str]:
        """Notes about the system itself, not about the company."""
        notes = ctx.config.get("report", "standing_notes")
        cuts = ctx.config.get("thresholds", "bands").values()
        out = [notes["thresholds"]] if any(not c["calibrated"] for c in cuts) else []
        return out if is_bearings(ctx.latest(IndustryScope)) else [notes["supported"], *out]

    def _link_fields(self, blocks: list[ReportBlock], claims: list[Claim], results: dict[str, AnalysisResult]) -> None:
        """A note on a missing figure names the form fields that fill it."""
        known = {c.key: c for c in claims if c.template_id == "note"}
        for block in blocks:
            for claim in (known[k] for k in block.claim_ids if k in known):
                ref = claim.slots["note"]
                result = results.get(ref.record_id)
                missing = result.values.get("missing", {}) if result else {}
                if fields := missing.get(ref.path.removeprefix("warnings/")):
                    block.content["fields"] = fields

    def _prose(self, section: str, title: str, paragraph: Paragraph, claims: list[Claim], brief: bool) -> ReportBlock:
        sentences = [{"text": ended(fill(s.text, claims)), "claims": s.claim_keys} for s in paragraph.sentences]
        keys = sorted({k for s in paragraph.sentences for k in s.claim_keys})
        text = " ".join(str(s["text"]) for s in sentences)
        content = {"text": text, "sentences": sentences, "writer": paragraph.writer}
        return typed_block(section, "text", title, content, keys, brief)

    def _section(
        self,
        section: str,
        title: str,
        claims: list[Claim],
        paragraphs: list[Paragraph],
        specs: list[ChartSpec],
        ids: dict[str, str],
        story: Storyline | None,
        table: dict[str, Any],
        above: set[str],
        covered: bool,
    ) -> list[ReportBlock]:
        mine = [c for c in claims if c.section == section]
        brief = section in table["brief_sections"]
        blocks: list[ReportBlock] = []
        written = [p for p in paragraphs if p.section == section and p.purpose == "section"]
        if written:
            if new := unsaid(written[-1], above):
                blocks.append(self._prose(section, title, new, claims, False))
        elif plain := [c for c in mine if c.claim_type != "caveat" and c.key not in above]:
            sentences = [{"text": c.rendered(), "claims": [c.key]} for c in plain]
            text = " ".join(str(s["text"]) for s in sentences)
            prose = {"text": text, "sentences": sentences, "writer": "template"}
            blocks.append(typed_block(section, "text", title, prose, [c.key for c in plain], False))
        for spec in specs:
            kind = {"card": "metric", "table": "table", "comparison": "comparison"}.get(spec.chart, "chart")
            if spec.fallback_table:
                kind = "table"
            shown = plain_rows(spec.data, table["column_names"]) if spec.fallback_table else spec.data
            content: dict[str, Any] = {
                "chart": ids.get(spec.title, spec.chart),
                "rows": shown,
                "alt": spec.alt,
                "references": spec.references,
            }
            note = table["table_notes"].get(content["chart"])
            general = any(c.template_id == "general_reduction" for c in claims)
            if note and (general or content["chart"] != "gap_values"):
                content["note"] = note
            if kind == "chart":
                content |= {"spec": spec.spec}
            blocks.append(typed_block(section, kind, spec.title, content, [], brief and kind in ("metric", "chart")))
        for claim in [c for c in mine if c.claim_type == "caveat" and c.key not in above]:
            note = {
                "text": claim.rendered(),
                "sentences": [{"text": claim.rendered(), "claims": [claim.key]}],
            }
            blocks.append(typed_block(section, "caveat", "Please note", note, [claim.key], brief))
        if not blocks and not written:
            why = story.missing.get(section) if story else None
            if section == "technology" and not covered:
                why = "The technology part does not cover this industry."
            text = why or "The data for this section is missing."
            blocks.append(
                typed_block(
                    section,
                    "caveat",
                    title,
                    {"text": text, "missing": True, "fillable": covered or section != "technology"},
                    [],
                    False,
                )
            )
        return blocks
