from __future__ import annotations

from app.acquisition.m07_fetch.connectors.base import good
from app.core.context import Context
from app.core.fetching import Fetched


async def fetch(ctx: Context, url: str, params: dict[str, str]) -> Fetched:
    """Company facts as JSON; the declared user agent is set by the fetcher."""
    return good(await ctx.fetch(url, "sec_edgar", accept=("application/json",)), "SEC EDGAR")
