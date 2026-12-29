from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import Field

from app.contracts.base import Basis, FigureStatus, Provenance, Record, SourceTier, Strict, Usage

Gate = Literal["C1", "C2", "C3"]


class Figure(Strict):
    field_id: str
    value: Decimal
    unit: str
    currency: str | None = None
    period: str
    status: FigureStatus = "actual"
    audited: bool = False
    scenario: Literal["low", "expected", "high"] | None = None
    basis_note: Literal["contract", "letter_of_intent", "estimate", "guess"] | None = None


class CompanyProfile(Record):
    name: str
    stage: Literal["operating", "new_line", "plan_only"] = "operating"
    products: list[str] = Field(default_factory=list)
    processes: list[str] = Field(default_factory=list)
    markets: list[str] = Field(default_factory=list)
    sites: list[str] = Field(default_factory=list)
    attributes: dict[str, str | float | bool | None] = Field(default_factory=dict)
    figures: list[Figure] = Field(default_factory=list)
    technology: dict[str, int | None] = Field(default_factory=dict)
    version: int = 1

    def figure(self, field_id: str, period: str | None = None, scenario: str | None = None) -> Figure | None:
        found = [
            f
            for f in self.figures
            if f.field_id == field_id
            and (period is None or f.period == period)
            and (scenario is None or f.scenario == scenario)
        ]
        found.sort(key=lambda f: (f.period, f.scenario in (None, "expected")))
        return found[-1] if found else None


class StageDecision(Record):
    stage: Literal["operating", "new_line", "plan_only"]
    report_label: str
    reasons: list[str]
    active_branches: list[str]


class CompletenessReport(Record):
    score: float
    missing_required: list[str]
    unlocked: list[str]
    locked: dict[str, list[str]]
    note: str


class CodeMatch(Strict):
    system: Literal["NIC", "HS", "NAICS", "CPC"]
    code: str
    description: str
    score: float


class IndustryScope(Record):
    product: str
    process: str | None = None
    market: str | None = None
    codes: list[CodeMatch] = Field(default_factory=list)
    decision: Literal["accepted", "review", "rejected"] = "review"
    margin: float = 0.0
    segments: dict[str, float] = Field(default_factory=dict)
    shared_cost_flags: list[str] = Field(default_factory=list)
    dmu: str = "firm-year"
    approved: bool = False


class VariableSet(Record):
    inputs: list[str]
    outputs: list[str]
    conditions: list[str] = Field(default_factory=list)
    dropped: dict[str, str] = Field(default_factory=dict)
    availability: dict[str, float] = Field(default_factory=dict)
    vif: dict[str, float] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    approved: bool = False


class ResearchBrief(Record):
    questions: dict[str, list[str]]


class Firm(Record):
    firm_id: str
    name: str
    aliases: list[str] = Field(default_factory=list)
    country: str | None = None
    identifiers: dict[str, str] = Field(default_factory=dict)
    codes: list[str] = Field(default_factory=list)
    description: str = ""
    source_ref: str = ""


class PeerGroup(Record):
    """A named set of peer files; a company uses exactly one."""

    name: str


class Evidence(Strict):
    record_id: str | None = None
    quote: str
    source_ref: str
    tier: SourceTier
    score: float | None = None


class Peer(Record):
    firm_id: str
    name: str
    role: Literal["leader", "mid_tier", "small", "upstream", "downstream", "unknown"] = "unknown"
    segment: str | None = None
    size_band: str | None = None
    similarity: float | None = None
    evidence: list[Evidence] = Field(default_factory=list)
    decision: Literal["include", "exclude", "review"] = "review"
    reason: str = ""
    found_by: list[str] = Field(default_factory=list)
    approved: bool = False


class FetchJob(Record):
    question: str
    topic: str
    source_id: str
    url: str
    params: dict[str, str] = Field(default_factory=dict)
    firm_id: str | None = None
    tier: SourceTier = SourceTier.OPEN_WEB
    fallbacks: list[str] = Field(default_factory=list)
    status: Literal["planned", "allowed", "denied", "merged", "done", "failed", "not_configured"] = "planned"
    reason: str = ""


class GapList(Record):
    needed: list[str]
    present: list[str]
    missing: list[str]
    stale: list[str]


class RawDocument(Record):
    firm_id: str | None = None
    origin: str
    fetched_at: datetime
    sha256: str
    size: int
    mime: str
    licence: str = "unspecified"
    doc_type: str = "unknown"
    period: str | None = None
    basis: Basis = "unknown"
    tier: SourceTier = SourceTier.DOCUMENT
    title: str = ""
    publisher: str | None = None
    published: date | None = None
    headers: dict[str, str] = Field(default_factory=dict)
    options: dict[str, str] = Field(default_factory=dict)


class DocumentLabel(Record):
    document_id: str
    doc_type: str
    period: str | None
    basis: Basis
    score: float
    decision: Literal["accept", "review"]


class Cell(Strict):
    text: str
    box: tuple[float, float, float, float] | None = None


class Table(Strict):
    page: int
    index: int
    caption: str = ""
    box: tuple[float, float, float, float] | None = None
    rows: list[list[Cell]]


class Page(Strict):
    number: int
    text: str
    headings: list[str] = Field(default_factory=list)
    ocr: bool = False
    quality: float = 1.0


class ParsedDocument(Record):
    document_id: str
    firm_id: str | None = None
    parser: str
    pages: list[Page]
    tables: list[Table] = Field(default_factory=list)
    checks: list[str] = Field(default_factory=list)


class SectionMap(Record):
    document_id: str
    firm_id: str | None = None
    sections: dict[str, list[int]]
    scores: dict[str, float] = Field(default_factory=dict)


class Chunk(Record):
    document_id: str
    firm_id: str | None = None
    page: int
    text: str
    section: str | None = None
    tier: SourceTier = SourceTier.DOCUMENT


class Observation(Record):
    firm_id: str
    fiscal_year: str
    variable: str
    value: Decimal
    unit: str
    currency: str | None = None
    price_base: str | None = None
    basis: Basis = "unknown"
    status: FigureStatus = "actual"
    comparative: bool = False
    stage: Literal["raw", "verified", "normalised", "resolved"] = "raw"
    flags: list[str] = Field(default_factory=list)
    provenance: Provenance


class Fact(Record):
    firm_id: str | None = None
    subject: str
    topic: str
    statement: str
    quote: str
    start: int | None = None
    end: int | None = None
    source_ref: str
    document_id: str | None = None
    dated: date | None = None
    tier: SourceTier
    publisher: str | None = None
    confidence: float = 1.0
    values: dict[str, Any] = Field(default_factory=dict)


class TechObservation(Record):
    firm_id: str
    capability: str
    level: int | None = Field(default=None, ge=0, le=4)
    quote: str | None = None
    source_ref: str | None = None
    document_id: str | None = None
    dated: date | None = None
    tier: SourceTier = SourceTier.OPEN_WEB
    score: float | None = None


class Taxonomy(Record):
    capabilities: list[dict[str, Any]]
    approved: bool = False
    label: str


class Edge(Record):
    source: str
    target: str
    relation: str
    confidence: float
    evidence: str = ""
    source_ref: str = ""
    tier: SourceTier = SourceTier.OPEN_WEB


class QualityFlag(Record):
    firm_id: str
    fiscal_year: str | None = None
    variable: str | None = None
    check: str
    severity: Literal["info", "warn", "reject"]
    message: str
    statistic: float | None = None
    observation_id: str | None = None


class CoverageReport(Record):
    firms_total: int
    firms_complete: int
    dropped: dict[str, str]
    missing: dict[str, int]
    share_covered: float | None = None
    note: str = ""


class CompanyFigures(Record):
    """The company's figures in the panel's unit and price base."""

    period: str
    scenario: Literal["actual", "low", "expected", "high"] = "actual"
    values: dict[str, float]
    unit: str
    factor: float = 1.0
    note: str = ""


class PanelSnapshot(Record):
    snapshot_id: str
    inputs: list[str]
    outputs: list[str]
    rows: list[dict[str, Any]]
    dropped: dict[str, str] = Field(default_factory=dict)
    lineage: dict[str, list[str]] = Field(default_factory=dict)
    unit: str
    file: str | None = None
    coverage: float = 0.0


class AnalysisResult(Record):
    module: str
    agent_id: str
    topic: str
    method_version: str = "1"
    snapshot_id: str | None = None
    seed: int | None = None
    values: dict[str, Any] = Field(default_factory=dict)
    intervals: dict[str, tuple[float, float]] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    references: list[str] = Field(default_factory=list)


class SlotRef(Strict):
    record_id: str
    path: str
    value: str
    format: Literal["number", "percent", "share", "money", "ratio", "text", "integer"] = "text"


class Claim(Record):
    key: str
    claim_type: Literal["position", "peer", "gap", "context", "caveat"]
    section: str
    template_id: str
    text: str
    slots: dict[str, SlotRef] = Field(default_factory=dict)
    references: list[str]
    quotes: list[str] = Field(default_factory=list)
    certainty: Literal["high", "medium", "low"] = "medium"
    value_at_stake: float = 0.0
    round: int = 0

    def rendered(self) -> str:
        out = self.text
        for name, slot in self.slots.items():
            out = out.replace("{" + f"{self.key}.{name}" + "}", slot.value)
        return out


class Verdict(Record):
    claim_id: str
    claim_key: str
    checker: str
    decision: Literal["pass", "rewrite", "drop"]
    reason: str = ""
    round: int = 0


class Sentence(Strict):
    text: str
    claim_keys: list[str]


class Paragraph(Record):
    section: str
    purpose: Literal["section", "brief", "answer"]
    sentences: list[Sentence]
    writer: Literal["qwen", "template"]
    status: Literal["draft", "checked", "dropped"] = "draft"


class ChartSpec(Record):
    chart: str
    title: str
    spec: dict[str, Any]
    data: list[dict[str, Any]] = Field(default_factory=list)
    alt: str = ""
    references: list[str] = Field(default_factory=list)
    section: str
    fallback_table: bool = False
    checks: list[str] = Field(default_factory=list)


class ReportBlock(Record):
    order: int
    section: str
    block_type: Literal["text", "metric", "table", "chart", "comparison", "evidence", "caveat", "question", "approval"]
    depth: Literal["brief", "full"] = "full"
    title: str = ""
    content: dict[str, Any] = Field(default_factory=dict)
    claim_ids: list[str] = Field(default_factory=list)


class Storyline(Record):
    headline_key: str | None
    section_order: list[str]
    limits: dict[str, int]
    missing: dict[str, str] = Field(default_factory=dict)


class ExportFile(Record):
    format: Literal["html", "pdf", "json", "csv"]
    depth: Literal["brief", "full"]
    path: str
    sha256: str


class JobPlan(Record):
    steps: dict[int, list[list[str]]]
    optional: list[str]
    skipped: dict[str, str] = Field(default_factory=dict)
    source: Literal["qwen", "default"] = "default"
    estimated_seconds: float = 0.0


class RunState(Record):
    status: Literal["queued", "running", "waiting", "resuming", "finished", "failed", "rejected", "cancelled"] = (
        "queued"
    )
    step: int = 0
    pending_gate: Gate | None = None
    goals: list[str] = Field(default_factory=list)
    depth: Literal["brief", "full"] = "full"
    seed: int = 7
    offline: bool = False
    question: str | None = None
    usage: Usage = Field(default_factory=Usage)
    message: str = ""
    app_version: str = ""
    run_format: int = 1


class ReviewItem(Record):
    kind: str
    subject: str
    question: str
    payload: dict[str, Any] = Field(default_factory=dict)
    options: list[str] = Field(default_factory=lambda: ["accept", "correct", "reject"])
    raised_by: str
    status: Literal["open", "accepted", "corrected", "rejected"] = "open"
    decision: dict[str, Any] = Field(default_factory=dict)


class ApprovalRecord(Record):
    gate: Gate
    decision: Literal["approve", "edit", "reject"]
    edits: dict[str, Any] = Field(default_factory=dict)
    actor: str = "founder"
    note: str = ""


class PolicyDecision(Record):
    subject: str
    check: str
    allowed: bool
    reason: str
    licence: str = "unspecified"


class ControlNote(Record):
    """Output of control and evaluation agents."""

    agent_id: str
    topic: str
    values: dict[str, Any] = Field(default_factory=dict)


class IndustryPack(Record):
    industry: str
    version: str
    valid_from: date
    valid_to: date
    change_note: str
    body: dict[str, Any]
    signature: str
