from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel

from app.api.deps import Svc, run_or_404
from app.api.questions import AnswerView, answer_view
from app.contracts import ControlNote, ExportFile, PanelSnapshot, ReportBlock
from app.core.errors import OutOfOrder, Unavailable
from app.core.runner import Job, Runner

router = APIRouter(prefix="/runs", tags=["report"])
Depth = Literal["brief", "full"]
Format = Literal["json", "html", "pdf"]


class Report(BaseModel):
    run_id: str
    company_id: str
    depth: Depth
    synthetic: bool
    snapshot_id: str | None
    seed: int
    blocks: list[dict[str, Any]]
    answer: AnswerView | None = None


def build_report(svc: Svc, run_id: str, depth: Depth) -> Report:
    state = run_or_404(svc, run_id)
    if state.status != "finished":
        raise OutOfOrder("the report is not ready", status=state.status, step=state.step)
    blocks = sorted(svc.store.find(ReportBlock, run_id=run_id), key=lambda b: b.order)
    if depth == "brief":
        blocks = [b for b in blocks if b.depth == "brief"]
    snapshots = svc.store.find(PanelSnapshot, run_id=run_id)
    asked = [
        n
        for n in svc.store.find(ControlNote, run_id=run_id)
        if n.topic == "answer" and state.question and n.values["question"] == state.question.strip()
    ]
    return Report(
        run_id=run_id,
        company_id=str(state.company_id),
        depth=depth,
        synthetic=state.synthetic,
        snapshot_id=snapshots[-1].snapshot_id if snapshots else None,
        seed=state.seed,
        blocks=[b.model_dump(mode="json", exclude={"company_id", "run_id", "supersedes"}) for b in blocks],
        answer=answer_view(svc, run_id, asked[0]) if asked else None,
    )


@router.get("/{run_id}/report", response_model=Report)
async def report(run_id: str, svc: Svc, depth: Depth = "full", format: Format = "json") -> Any:
    """The finished report as data, a web page or a PDF."""
    body = build_report(svc, run_id, depth)
    if format == "json":
        return body
    params = {"depth": depth, "format": format}
    done = await Runner(svc).execute(Job(f"M24.4#{depth}-{format}", 13, params=params), run_or_404(svc, run_id))
    if done["count"] == 0:
        raise Unavailable("the report could not be exported", reason=[p["message"] for p in done["problems"]])
    file = [f for f in svc.store.find(ExportFile, run_id=run_id) if (f.depth, f.format) == (depth, format)][-1]
    media = {"html": "text/html; charset=utf-8", "pdf": "application/pdf"}[format]
    headers = {
        "Content-Disposition": f'inline; filename="report-{depth}.{format}"',
        "X-Content-Type-Options": "nosniff",
    }
    return Response(await asyncio.to_thread(Path(file.path).read_bytes), media_type=media, headers=headers)
