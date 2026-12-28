"""One small request to each source that needs a key. Run with: pytest -m live"""

import json

import pytest

from app.acquisition.m07_fetch.api_connector_pool import CONNECTORS
from app.acquisition.m07_fetch.connectors import epo_ops
from app.core.context import Context
from app.core.settings import Settings
from app.domain.m14_technology.patent_agent import read_portfolio

pytestmark = pytest.mark.live
YEAR = "2023"
CASES = {
    "sec_edgar": (("sec_contact_name", "sec_contact_email"), {"cik": "0000098362"}, {}, "facts"),
    "epo_ops": (("epo_ops_key", "epo_ops_secret"), {}, {"q": 'ti="ball bearing" and pd=2023'}, "exchange-document"),
    "openalex": (("openalex_api_key",), {}, {"search": "ball bearing", "group_by": "publication_year"}, "group_by"),
    "comtrade": (
        ("comtrade_api_key",),
        {},
        {"reporterCode": "699", "partnerCode": "0", "period": YEAR, "cmdCode": "8482", "flowCode": "M,X"},
        "data",
    ),
}


@pytest.mark.parametrize("source", CASES)
async def test_source_answers_in_the_shape_the_reader_expects(source, make_services):
    names, parts, params, expected = CASES[source]
    own = Settings()
    if not own.configured(*names):
        pytest.skip(f"{', '.join(n.upper() for n in names)} still dummy")
    epo_ops._token.clear()
    services = make_services(settings={n: getattr(own, n) for n in names})
    agent = services.registry.get("M07.1").manifest
    ctx = Context(services, agent, "co1", "run1", synthetic=True, offline=False)
    address = ctx.config.get("sources", "sources", source, "request")["url"].format(**parts)
    answer = await CONNECTORS[source](ctx, address, params)
    assert answer.status == 200
    text = answer.content.decode("utf-8")
    if source == "epo_ops":
        families, total = read_portfolio(answer.content)
        assert total > 0 and families
        assert all(f.numbers and f.title and f.first and f.classes and f.applicants for f in families)
    assert expected in text if source == "epo_ops" else json.loads(text)[expected]
