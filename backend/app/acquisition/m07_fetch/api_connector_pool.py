from __future__ import annotations

from app.acquisition.m07_fetch.connectors import epo_ops, gdelt, open_data, openalex, sec_edgar
from app.acquisition.m07_fetch.connectors.base import Connector
from app.acquisition.m07_fetch.saving import store_answer
from app.contracts import FetchJob, Firm, Problem, RawDocument, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.errors import AppError
from app.core.fetching import Fetched
from app.nlp.names import normalise_name

CONNECTORS: dict[str, Connector] = {
    "sec_edgar": sec_edgar.fetch,
    "epo_ops": epo_ops.fetch,
    "openalex": openalex.fetch,
    "gdelt": gdelt.fetch,
    "world_bank": open_data.world_bank,
    "gleif": open_data.gleif,
    "comtrade": open_data.comtrade,
}


async def patents_and_papers(ctx: Context, job: FetchJob) -> Fetched:
    return await CONNECTORS[job.source_id](ctx, job.url, job.params)


async def parent_record(ctx: Context, job: FetchJob, answer: Fetched) -> RawDocument | None:
    """One further request for the parent that a LEI record names."""
    firm = next((f for f in ctx.read(Firm) if f.firm_id == job.firm_id), None)
    found = open_data.parent_link(answer.content, normalise_name(firm.name)) if firm else None
    if found is None:
        return None
    child, url = found
    parent = await open_data.gleif(ctx, url, {})
    record = store_answer(ctx, job.model_copy(update={"url": url, "params": {}}), parent, "lei_parent")
    return record.model_copy(update={"options": {**record.options, "child": child}})


async def more_patents(ctx: Context, job: FetchJob, answer: Fetched) -> list[RawDocument]:
    """Later pages of a patent search, each saved as its own file."""
    pages = ctx.config.get("sources", "sources", "epo_ops", "max_pages")
    out = []
    for part in epo_ops.further_ranges(answer.content, pages):
        page = job.model_copy(update={"params": {**job.params, "Range": part}})
        out.append(store_answer(ctx, page, await epo_ops.fetch(ctx, page.url, page.params), "patents"))
    return out


class ApiConnectorPool(BaseAgent):
    manifest = manifest(
        "M07.1", "API Connector Pool", "worker", "FetchJob Firm", "RawDocument FetchJob", timeout_s=1800, max_tries=1
    )
    sub_agents = {
        "SEC EDGAR": sec_edgar.fetch,
        "OpenAlex and EPO patents": patents_and_papers,
        "GDELT news index": gdelt.fetch,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        table = ctx.config.load("sources")["sources"]
        jobs = [j for j in ctx.read(FetchJob) if j.status == "allowed" and j.source_id in CONNECTORS]
        if ctx.offline:
            problems = [Problem(code="offline", message=f"{len(jobs)} requests were not sent")] if jobs else []
            return Result.of([j.revise(status="failed", reason="the run is offline") for j in jobs], problems)
        out: list[Record] = []
        problems = []
        for job in jobs:
            store = ctx.services.store
            try:
                answer = await patents_and_papers(ctx, job)
            except (AppError, TimeoutError) as error:
                store.count_up(f"bad:{job.source_id}")
                reason = str(error) or "timed out"
                problems.append(Problem(code=getattr(error, "code", "timeout"), message=reason, subject=job.source_id))
                out.append(job.revise(status="failed", reason=reason))
                continue
            store.count_up(f"good:{job.source_id}")
            if job.source_id == "gleif":
                try:
                    extra = await parent_record(ctx, job, answer)
                    out += [extra] if extra else []
                except (AppError, TimeoutError) as error:
                    problems.append(Problem(code="no_parent", message=str(error) or "timed out", subject="gleif"))
            if job.source_id == "epo_ops":
                try:
                    out += await more_patents(ctx, job, answer)
                except (AppError, TimeoutError) as error:
                    problems.append(Problem(code="no_page", message=str(error) or "timed out", subject="epo_ops"))
            out += [store_answer(ctx, job, answer, table[job.source_id]["doc_type"]), job.revise(status="done")]
        return Result.of(out, problems)
