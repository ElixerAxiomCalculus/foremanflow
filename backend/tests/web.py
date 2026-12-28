"""A pretend internet for the fetcher."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx

from app.core.context import Services

Handler = Callable[[httpx.Request], httpx.Response]


async def public(host: str) -> list[str]:
    return ["93.184.215.14"]


def connect(services: Services, handler: Handler, resolver: Any = public) -> list[httpx.Request]:
    """Answer every request from the handler and keep a list of them."""
    sent: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return handler(request)

    fetcher = services.fetcher
    fetcher.resolver = resolver
    fetcher.backoff = 0.0
    fetcher.client = lambda: httpx.AsyncClient(  # type: ignore[method-assign]
        transport=httpx.MockTransport(answer), follow_redirects=False, trust_env=False
    )
    for source in fetcher.table["sources"].values():
        source["rate"] = {"requests": 1000, "seconds": 1}
    return sent


def add_site(services: Services, host: str = "synthetic.example.com", name: str = "site") -> None:
    services.fetcher.table["sources"][name] = {
        "name": "Synthetic site",
        "hosts": [host],
        "tier": 2,
        "kind": "site",
        "licence": "test only",
        "rate": {"requests": 1000, "seconds": 1},
        "keys": [],
        "topics": [],
    }
