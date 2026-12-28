from __future__ import annotations

import re

from app.contracts import CompanyProfile, FetchJob, PolicyDecision, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.privacy import Confidential, leak_in

EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PHONE = re.compile(r"(?<!\d)(?:\+?91[-\s]?)?[6-9]\d{9}(?!\d)")


def isolate(profile: CompanyProfile) -> Confidential:
    return Confidential.of(profile)


def strip_personal(text: str) -> str:
    """Remove e-mail addresses and phone numbers."""
    return PHONE.sub("[phone removed]", EMAIL.sub("[email removed]", text))


class ConfidentialityGuard(BaseAgent):
    manifest = manifest(
        "M02.2", "Confidentiality Guard", "worker", "CompanyProfile FetchJob", "PolicyDecision FetchJob"
    )
    sub_agents = {
        "Company data isolation": isolate,
        "Outbound redactor": leak_in,
        "Personal-data filter": strip_personal,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        profile = ctx.latest(CompanyProfile)
        if profile is None:
            return Result.missing("company profile")
        terms = isolate(profile)
        out: list[Record] = []
        for job in [j for j in ctx.read(FetchJob) if j.status == "allowed"]:
            hit = leak_in(f"{job.url} {job.params}", terms)
            allowed = hit is None
            reason = "no company data in the request" if allowed else f"holds a company {hit}"
            out.append(PolicyDecision(subject=job.id, check="confidentiality", allowed=allowed, reason=reason))
            if not allowed:
                out.append(job.revise(status="denied", reason=reason))
        return Result.of(out)
