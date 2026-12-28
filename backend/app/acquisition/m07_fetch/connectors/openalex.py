from __future__ import annotations

from app.acquisition.m07_fetch.connectors.base import good
from app.core.context import Context
from app.core.errors import RateLimited
from app.core.fetching import Fetched
from app.core.limits import limit_of

# More than one request costs; a request that could pass the limit is not sent.
DEAREST = 0.01


async def fetch(ctx: Context, url: str, params: dict[str, str]) -> Fetched:
    """Paper counts; the key goes in a header so it never enters a stored address."""
    key = f"openalex_usd:{ctx.clock.today().isoformat()}"
    store = ctx.services.store
    if store.counter(key) + DEAREST > limit_of("openalex", ctx.config, ctx.settings):
        raise RateLimited("the daily OpenAlex budget is used up")
    secret = ctx.settings.openalex_api_key.get_secret_value()
    answer = await ctx.fetch(url, "openalex", params=params, headers={"Authorization": f"Bearer {secret}"})
    store.count_up(key, float(answer.headers.get("x-ratelimit-cost-usd") or 0.0))
    return good(answer, "OpenAlex")
