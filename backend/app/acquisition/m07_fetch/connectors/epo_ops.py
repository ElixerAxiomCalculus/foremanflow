from __future__ import annotations

import asyncio
import json
import re
import time

from app.acquisition.m07_fetch.connectors.base import good
from app.core.context import Context
from app.core.errors import RateLimited
from app.core.fetching import Fetched
from app.core.limits import limit_of

TOKEN_URL = "https://ops.epo.org/3.2/auth/accesstoken"
PAGE = 100
_token: dict[tuple[str, str], tuple[str, float]] = {}
_next: dict[str, float] = {}


def quota_key(ctx: Context) -> str:
    year, week, _ = ctx.clock.today().isocalendar()
    return f"epo_bytes:{year}-{week}"


async def token(ctx: Context) -> str:
    """OAuth client credentials; the token lives about 20 minutes."""
    settings = ctx.settings
    key, secret = settings.epo_ops_key.get_secret_value(), settings.epo_ops_secret.get_secret_value()
    held = _token.get((key, secret))
    if held and held[1] > time.monotonic():
        return held[0]
    answer = await ctx.fetch(
        TOKEN_URL,
        "epo_ops",
        method="POST",
        data={"grant_type": "client_credentials"},
        auth=(key, secret),
    )
    body = json.loads(good(answer, "EPO sign-in").content)
    _token[(key, secret)] = (body["access_token"], time.monotonic() + float(body["expires_in"]) - 60)
    return str(body["access_token"])


def search_gap(headers: dict[str, str]) -> float:
    """Seconds until the next search; EPO allows fewer a minute when it is busy."""
    allowed = re.search(r"search=\w+:(\d+)", headers.get("x-throttling-control", ""))
    return 60 / max(int(allowed[1]), 1) if allowed else 0.0


def further_ranges(content: bytes, pages: int) -> list[str]:
    """Pages after the first, up to the reviewed number."""
    total = re.search(rb'total-result-count="(\d+)"', content)
    last = min(int(total[1]), pages * PAGE) if total else 0
    return [f"{start}-{min(start + PAGE - 1, last)}" for start in range(PAGE + 1, last + 1, PAGE)]


async def fetch(ctx: Context, url: str, params: dict[str, str]) -> Fetched:
    limit = limit_of("epo_ops", ctx.config, ctx.settings)
    store = ctx.services.store
    # The largest answer that is accepted must still fit.
    if store.counter(quota_key(ctx)) + ctx.config.get("sources", "defaults", "max_bytes") > limit:
        raise RateLimited("the weekly EPO allowance is used up")
    headers = {
        "Authorization": f"Bearer {await token(ctx)}",
        "Accept": "application/exchange+xml",
    }
    await asyncio.sleep(max(0.0, _next.get("search", 0.0) - time.monotonic()))
    answer = await ctx.fetch(url, "epo_ops", params=params, headers=headers)
    _next["search"] = time.monotonic() + search_gap(answer.headers)
    used = float(answer.headers.get("x-registeredquotaperweek-used") or 0)
    have = store.counter(quota_key(ctx))
    # The server's own count wins when it is higher than ours.
    store.count_up(quota_key(ctx), max(len(answer.content), used - have))
    if answer.headers.get("x-rejection-reason"):
        raise RateLimited("EPO refused the request", reason=answer.headers["x-rejection-reason"])
    # A name without patents gets a 404, which is an answer and not a fault.
    if answer.status == 404 and b"EntityNotFound" in answer.content:
        return answer
    return good(answer, "EPO OPS")
