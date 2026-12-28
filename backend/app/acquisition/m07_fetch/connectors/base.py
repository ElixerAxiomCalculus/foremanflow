from __future__ import annotations

from collections.abc import Awaitable, Callable

from app.core.context import Context
from app.core.errors import RateLimited, Unavailable
from app.core.fetching import Fetched

Connector = Callable[[Context, str, dict[str, str]], Awaitable[Fetched]]


def good(answer: Fetched, source: str) -> Fetched:
    """Turn an unusable status into a named error."""
    if answer.status == 429:
        raise RateLimited(f"{source} asked us to slow down")
    if answer.status >= 400:
        raise Unavailable(f"{source} answered {answer.status}", status=answer.status)
    return answer
