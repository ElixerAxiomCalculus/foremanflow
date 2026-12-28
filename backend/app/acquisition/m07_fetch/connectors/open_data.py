from __future__ import annotations

import json
from typing import Any

from app.acquisition.m07_fetch.connectors.base import good
from app.core.context import Context
from app.core.fetching import Fetched
from app.nlp.names import normalise_name


async def world_bank(ctx: Context, url: str, params: dict[str, str]) -> Fetched:
    return good(await ctx.fetch(url, "world_bank", params=params), "World Bank")


async def gleif(ctx: Context, url: str, params: dict[str, str]) -> Fetched:
    headers = {"Accept": "application/vnd.api+json"}
    return good(await ctx.fetch(url, "gleif", params=params, headers=headers), "GLEIF")


def parent_link(reply: bytes, wanted: str) -> tuple[str, str] | None:
    """LEI and parent address of the record with this plain name."""
    try:
        rows: list[dict[str, Any]] = json.loads(reply)["data"]
    except (ValueError, KeyError, TypeError):
        return None
    for row in rows if isinstance(rows, list) else []:
        link = row["relationships"].get("direct-parent", {}).get("links", {}).get("lei-record")
        if link and normalise_name(row["attributes"]["entity"]["legalName"]["name"]) == wanted:
            return str(row["id"]), str(link)
    return None


async def comtrade(ctx: Context, url: str, params: dict[str, str]) -> Fetched:
    headers = {"Ocp-Apim-Subscription-Key": ctx.settings.comtrade_api_key.get_secret_value()}
    return good(await ctx.fetch(url, "comtrade", params=params, headers=headers), "UN Comtrade")
