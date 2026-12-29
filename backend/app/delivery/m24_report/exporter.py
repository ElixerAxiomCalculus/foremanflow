from __future__ import annotations

import asyncio
import csv
import io
import json
import os
import subprocess
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import vl_convert
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from app.contracts import (
    CompanyProfile,
    ExportFile,
    PanelSnapshot,
    Problem,
    Record,
    ReportBlock,
    Result,
    RunState,
    Task,
)
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.errors import Unavailable
from app.core.hashing import sha256_bytes
from app.core.settings import BACKEND_ROOT, Settings

Depth = Literal["brief", "full"]
Format = Literal["html", "pdf", "json", "csv"]


def at_depth(blocks: list[ReportBlock], depth: Depth) -> list[ReportBlock]:
    ordered = sorted(blocks, key=lambda b: b.order)
    return [b for b in ordered if b.depth == "brief"] if depth == "brief" else ordered


@lru_cache(maxsize=64)
def picture(spec: str) -> str:
    """Chart as an inline drawing, so the page needs no script."""
    return str(vl_convert.vegalite_to_svg(spec))


def html(blocks: list[ReportBlock], titles: dict[str, str], head: dict[str, Any]) -> str:
    """One self-contained page: no script, no outside file."""
    env = Environment(
        loader=FileSystemLoader(BACKEND_ROOT / "config" / "templates"),
        undefined=StrictUndefined,
        autoescape=select_autoescape(["html", "j2"], default=True),
    )
    sections: dict[str, dict[str, Any]] = {}
    for b in blocks:
        view: dict[str, Any] = {
            "block_type": b.block_type,
            "title": b.title,
            "content": {"sentences": [], "note": None, **b.content},
            "quoted": any(c.get("quotes") for c in b.content.get("claims", [])),
            "claim_ids": b.claim_ids,
        }
        if b.block_type == "chart":
            view["svg"] = picture(json.dumps(b.content["spec"]))
        if b.block_type in ("table", "comparison"):
            view["columns"] = list(dict.fromkeys(k for r in b.content["rows"] for k in r))
        if b.block_type == "metric":
            view["content"]["rows"] = [{"low": None, "high": None, "raw": None, **r} for r in b.content["rows"]]
        sections.setdefault(b.section, {"title": titles[b.section], "blocks": []})["blocks"].append(view)
    return env.get_template("report.html.j2").render(sections=list(sections.values()), **head)


def pdf(page: Path, target: Path, timeout: float = 90) -> None:
    """Print through the installed browser in a separate process."""
    keep = (
        "SYSTEMROOT",
        "PATH",
        "TEMP",
        "TMP",
        "LOCALAPPDATA",
        "APPDATA",
        "USERPROFILE",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "PROGRAMDATA",
        "PYTHONDONTWRITEBYTECODE",
        "PYTHONPYCACHEPREFIX",
    )
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    try:
        done = subprocess.run(
            [sys.executable, "-m", "app.delivery.pdf_worker", str(page), str(target)],
            cwd=BACKEND_ROOT,
            env=env,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise Unavailable("the browser took too long to print the report") from error
    if done.returncode or not target.exists():
        raise Unavailable("the report could not be printed", reason=done.stderr.decode(errors="replace")[-300:])


def json_and_csv(blocks: list[ReportBlock]) -> tuple[bytes, bytes]:
    """Every block as JSON, and every claim's figures as rows."""
    body = [b.model_dump(mode="json", exclude={"company_id", "run_id", "supersedes"}) for b in blocks]
    text = io.StringIO()
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(["claim", "statement", "certainty", "slot", "value", "record_id", "path"])
    for b in blocks:
        for c in b.content.get("claims", []) if b.block_type == "evidence" else []:
            for f in c["figures"] or [{"slot": "", "value": "", "record_id": "", "path": ""}]:
                # A leading sign that spreadsheets read as a formula is made plain text.
                cells = [c["claim"], c["text"], c["certainty"], f["slot"], f["value"], f["record_id"], f["path"]]
                writer.writerow([f"'{v}" if str(v)[:1] in ("=", "+", "@", "-") else v for v in cells])
    return json.dumps(body, ensure_ascii=False, indent=1).encode(), text.getvalue().encode("utf-8-sig")


def head_of(
    profile: CompanyProfile | None, state: RunState, snapshot: PanelSnapshot | None, today: str
) -> dict[str, Any]:
    name = profile.name if profile else "Company"
    source = f"Panel {snapshot.snapshot_id}, seed {state.seed}" if snapshot else "No panel"
    return {"title": f"ForemanFlow report: {name}", "subtitle": today, "source": source, "synthetic": state.synthetic}


def export(
    settings: Settings,
    blocks: list[ReportBlock],
    titles: dict[str, str],
    head: dict[str, Any],
    run_id: str,
    depth: Depth,
    wanted: Format,
) -> ExportFile:
    folder = settings.data_path / "exports" / run_id
    folder.mkdir(parents=True, exist_ok=True)
    chosen, target = at_depth(blocks, depth), folder / f"report-{depth}.{wanted}"
    if wanted in ("html", "pdf"):
        page = folder / f"report-{depth}.html"
        page.write_text(html(chosen, titles, head), encoding="utf-8")
        if wanted == "pdf":
            pdf(page, target)
    else:
        target.write_bytes(json_and_csv(chosen)[0 if wanted == "json" else 1])
    return ExportFile(format=wanted, depth=depth, path=str(target), sha256=sha256_bytes(target.read_bytes()))


class Exporter(BaseAgent):
    manifest = manifest(
        "M24.4", "Exporter", "worker", "ReportBlock CompanyProfile RunState PanelSnapshot", "ExportFile", timeout_s=300
    )
    sub_agents = {"HTML": html, "PDF": pdf, "JSON and CSV": json_and_csv}

    async def run(self, task: Task, ctx: Context) -> Result:
        blocks, state = ctx.read(ReportBlock), ctx.run_state()
        if not blocks or state is None:
            return Result.missing("report blocks")
        head = head_of(ctx.profile(), state, ctx.latest(PanelSnapshot), ctx.clock.today().isoformat())
        titles = ctx.config.get("report", "sections")
        jobs: list[tuple[Depth, Format]] = [("full", "html"), ("full", "json"), ("full", "csv"), ("brief", "html")]
        if "format" in task.params:
            jobs = [(task.params["depth"], task.params["format"])]
        out: list[Record] = []
        problems = []
        for depth, wanted in jobs:
            try:
                out.append(
                    await asyncio.to_thread(
                        export, ctx.settings, blocks, titles, head, str(state.run_id), depth, wanted
                    )
                )
            except Unavailable as error:
                problems.append(Problem(code="export", message=str(error)[:300], subject=wanted))
        return Result.of(out, problems)
