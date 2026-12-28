from __future__ import annotations

import json

from app.acquisition.m07_fetch.connectors.base import good
from app.core.context import Context
from app.core.errors import Unavailable
from app.core.fetching import Fetched


async def fetch(ctx: Context, url: str, params: dict[str, str]) -> Fetched:
    """Links and dates only; article text is never collected here."""
    answer = good(await ctx.fetch(url, "gdelt", params=params), "GDELT")
    try:
        json.loads(answer.content or b"{}", strict=False)
    except ValueError as error:
        raise Unavailable("GDELT answered with a message instead of data") from error
    return answer
