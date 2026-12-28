from __future__ import annotations

from datetime import timedelta

import httpx
from url_normalize import url_normalize

from app.contracts import FetchJob, RawDocument, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.hashing import stable_hash


def canonical(url: str, params: dict[str, str] | None = None) -> str:
    """One spelling for each address, with sorted parameters."""
    base = httpx.URL(url)
    merged = {**dict(base.params), **(params or {})}
    full = httpx.URL(url.split("?")[0], params=dict(sorted(merged.items())))
    return str(url_normalize(str(full))).split("#")[0]


def same_content(files: list[RawDocument], sha256: str) -> bool:
    return any(f.sha256 == sha256 for f in files)


def merge_jobs(jobs: list[FetchJob]) -> tuple[list[FetchJob], list[FetchJob]]:
    """First job for each address, and the repeats."""
    seen: set[str] = set()
    keep: list[FetchJob] = []
    repeats: list[FetchJob] = []
    for job in jobs:
        key = stable_hash(canonical(job.url, job.params))
        (repeats if key in seen else keep).append(job)
        seen.add(key)
    return keep, repeats


class RequestDeduplicator(BaseAgent):
    manifest = manifest("M06.4", "Request Deduplicator", "worker", "FetchJob RawDocument", "FetchJob")
    sub_agents = {"URL canonicaliser": canonical, "Content-hash test": same_content, "Job merger": merge_jobs}

    async def run(self, task: Task, ctx: Context) -> Result:
        jobs = [j for j in ctx.read(FetchJob) if j.status == "allowed"]
        keep, repeats = merge_jobs(jobs)
        needs = ctx.config.load("retrieval")["needs"]
        have = {f.origin: f for f in ctx.read(RawDocument)}
        out: list[Record] = [j.revise(status="merged", reason="same address as another job") for j in repeats]
        for job in keep:
            old = have.get(canonical(job.url, job.params))
            age = timedelta(days=needs.get(job.topic, {}).get("max_age_days", 30))
            if old and ctx.clock.now() - old.fetched_at <= age:
                out.append(job.revise(status="merged", reason="already stored"))
        return Result.of(out)
