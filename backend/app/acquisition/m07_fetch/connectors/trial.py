from __future__ import annotations

from typing import Any

from app.acquisition.m07_fetch.connectors import epo_ops, open_data, openalex, sec_edgar
from app.contracts import AgentManifest
from app.core.context import Context, Services
from app.core.errors import AppError, NotConfigured, RateLimited

# One small public question for each source.
QUESTIONS: dict[str, tuple[Any, str, dict[str, str]]] = {
    "sec_edgar": (
        sec_edgar.fetch,
        "https://data.sec.gov/api/xbrl/companyconcept/CIK0000320193/dei/EntityCommonStockSharesOutstanding.json",
        {},
    ),
    "openalex": (openalex.fetch, "https://api.openalex.org/works", {"per-page": "1", "select": "id"}),
    "epo_ops": (
        epo_ops.fetch,
        "https://ops.epo.org/3.2/rest-services/published-data/search",
        {"q": "ti=bearing", "Range": "1-1"},
    ),
    "comtrade": (
        open_data.comtrade,
        "https://comtradeapi.un.org/data/v1/get/C/A/HS",
        {"reporterCode": "699", "partnerCode": "0", "period": "2022", "cmdCode": "8482", "flowCode": "M"},
    ),
}
REFUSED = {400, 401, 403}


async def ask(services: Services, manifest: AgentManifest, source_id: str) -> tuple[str, str]:
    """The result as one word and one plain sentence."""
    fetch, url, params = QUESTIONS[source_id]
    try:
        await fetch(Context(services, manifest, None, None), url, params)
    except NotConfigured:
        return "not_set", "Nothing is saved for this source yet."
    except RateLimited:
        return "busy", "The service asks us to wait, or your limit is used up. Try again later."
    except (AppError, TimeoutError) as error:
        if getattr(error, "details", {}).get("status") in REFUSED:
            return "refused", "The service did not accept this key. Check it for missing characters and save it again."
        return "unreachable", "The service could not be reached. Check the internet connection and try again."
    return "works", "It works. The service answered."
