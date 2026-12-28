from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from protego import Protego

from app.contracts import FetchJob, PolicyDecision, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def allow_listed(table: dict[str, Any], url: str, source_id: str | None = None) -> str | None:
    """Source id that owns the host, or None when it is not reviewed."""
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.port not in (None, 443):
        return None
    for name, source in table["sources"].items():
        if parts.hostname.lower() in source["hosts"] and source_id in (None, name):
            return str(name)
    return None


def robots_allow(robots_txt: str, url: str, agent: str) -> bool:
    return bool(Protego.parse(robots_txt).can_fetch(url, agent))


def licence_of(table: dict[str, Any], source_id: str) -> str:
    return str(table["sources"][source_id]["licence"])


class SourcePolicyChecker(BaseAgent):
    manifest = manifest("M02.1", "Source Policy Checker", "worker", "FetchJob", "PolicyDecision FetchJob")
    sub_agents = {
        "Allow-list registry": allow_listed,
        "robots.txt check": robots_allow,
        "Licence tagger": licence_of,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        table = ctx.config.load("sources")
        out: list[Record] = []
        for job in [j for j in ctx.read(FetchJob) if j.status == "planned"]:
            source = allow_listed(table, job.url, job.source_id)
            allowed = source is not None
            reason = "host is on the reviewed list" if allowed else "host is not on the reviewed list"
            if source and table["sources"][source]["kind"] == "site":
                text = await ctx.robots(job.url) if not ctx.offline else ""
                allowed = robots_allow(text, job.url, table["defaults"]["user_agent"])
                reason = "allowed by robots.txt" if allowed else "disallowed by robots.txt"
            licence = licence_of(table, source) if source else "none"
            out.append(PolicyDecision(subject=job.url, check="source", allowed=allowed, reason=reason, licence=licence))
            status = "allowed" if allowed else "denied"
            out.append(job.revise(status=status, reason=reason))
        return Result.of(out)
