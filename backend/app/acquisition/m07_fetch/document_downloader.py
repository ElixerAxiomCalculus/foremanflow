from __future__ import annotations

import re

from app.acquisition.m07_fetch.saving import store_answer
from app.contracts import FetchJob, Problem, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.errors import AppError

ACCEPT = ("application/pdf",)


def is_annual_report(text: str) -> bool:
    return bool(re.search(r"annual[-_ ]?report|integrated[-_ ]?report|10-?k", text, re.IGNORECASE))


def is_presentation(text: str) -> bool:
    return bool(re.search(r"presentation|investor|earnings", text, re.IGNORECASE))


def is_datasheet(text: str) -> bool:
    return bool(re.search(r"data[-_ ]?sheet|catalogue|catalog|specification", text, re.IGNORECASE))


def kind_of(text: str) -> str:
    """Document type from its address or title; the classifier checks it later."""
    for test, name in (
        (is_annual_report, "annual_report"),
        (is_datasheet, "datasheet"),
        (is_presentation, "investor_presentation"),
    ):
        if test(text):
            return name
    return "unknown"


class DocumentDownloader(BaseAgent):
    manifest = manifest(
        "M07.3", "Document Downloader", "worker", "FetchJob", "RawDocument FetchJob", timeout_s=900, max_tries=1
    )
    sub_agents = {
        "Annual reports": is_annual_report,
        "Investor presentations": is_presentation,
        "Product datasheets": is_datasheet,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        jobs = [j for j in ctx.read(FetchJob) if j.status == "allowed" and j.topic == "document"]
        if ctx.offline:
            problems = [Problem(code="offline", message=f"{len(jobs)} files were not fetched")] if jobs else []
            return Result.of([j.revise(status="failed", reason="the run is offline") for j in jobs], problems)
        out: list[Record] = []
        problems = []
        for job in jobs:
            try:
                answer = await ctx.fetch(job.url, job.source_id, params=job.params or None, accept=ACCEPT)
            except (AppError, TimeoutError) as error:
                problems.append(Problem(code=getattr(error, "code", "timeout"), message=str(error), subject=job.url))
                out.append(job.revise(status="failed", reason=str(error) or "timed out"))
                continue
            out += [store_answer(ctx, job, answer, kind_of(f"{job.url} {job.question}")), job.revise(status="done")]
        return Result.of(out, problems)
