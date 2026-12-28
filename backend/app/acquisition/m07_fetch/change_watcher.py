from __future__ import annotations

import re
from datetime import datetime, timedelta

from simhash import Simhash

from app.contracts import ControlNote, Problem, RawDocument, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.errors import AppError
from app.repository.vault import read_raw, save_raw


def due_for_check(files: list[RawDocument], now: datetime, age_days: int) -> list[RawDocument]:
    """Old web files whose server gave us a version mark; patents are renewed by their own search."""
    return [
        f
        for f in files
        if f.doc_type != "patents"
        and f.origin.startswith("https://")
        and f.headers
        and now - f.fetched_at > timedelta(days=age_days)
    ]


def text_distance(old: bytes, new: bytes) -> int:
    """SimHash distance between the words of two pages."""

    def mark(data: bytes) -> Simhash:
        return Simhash(re.findall(r"\w+", re.sub(r"<[^>]+>", " ", data.decode("utf-8", errors="ignore")).lower()))

    return int(mark(old).distance(mark(new)))


def needs_refresh(distance: int, limit: int) -> bool:
    return distance > limit


class ChangeWatcher(BaseAgent):
    manifest = manifest(
        "M07.5", "Change Watcher", "worker", "RawDocument", "RawDocument ControlNote", timeout_s=600, max_tries=1
    )
    sub_agents = {
        "New-filing watcher": due_for_check,
        "Page difference check": text_distance,
        "Refresh trigger": needs_refresh,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        table = ctx.config.load("retrieval")
        files = due_for_check(ctx.read(RawDocument), ctx.clock.now(), table["conditional_age_days"])
        out: list[Record] = []
        problems: list[Problem] = []
        changed = 0
        for file in [] if ctx.offline else files:
            headers = {}
            if etag := file.headers.get("etag"):
                headers["If-None-Match"] = etag
            if stamp := file.headers.get("last-modified"):
                headers["If-Modified-Since"] = stamp
            try:
                answer = await ctx.fetch(file.origin, file.options.get("source_id", ""), headers=headers)
            except (AppError, TimeoutError) as error:
                problems.append(Problem(code="watch", message=str(error), subject=file.origin))
                continue
            if answer.status != 200:
                continue
            distance = text_distance(read_raw(ctx.settings, file.sha256), answer.content)
            if needs_refresh(distance, table["simhash_distance"]):
                changed += 1
                sha = save_raw(ctx.settings, answer.content)
                out.append(file.revise(sha256=sha, size=len(answer.content), fetched_at=ctx.clock.now()))
        values = {"due": len(files), "changed": changed, "offline": ctx.offline}
        return Result.of([*out, ControlNote(agent_id="M07.5", topic="changes", values=values)], problems)
