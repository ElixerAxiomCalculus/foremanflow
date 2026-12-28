"""Fetch safety: nothing unlisted, private, oversized or confidential goes through."""

import httpx
import pytest

from app.contracts import FetchJob
from app.core.errors import NotConfigured, PolicyDenied, RateLimited, TooLarge
from app.core.fetching import public_address
from app.core.privacy import Confidential
from tests.conftest import make_profile
from tests.web import add_site, connect

URL = "https://api.gdeltproject.org/api/v2/doc/doc"


def ok(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, text='{"articles": []}', headers={"content-type": "application/json"})


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example.com/x",
        "http://api.gdeltproject.org/x",
        "https://api.gdeltproject.org:8443/x",
        "https://user:pw@api.gdeltproject.org/x",
        "https://api.gdeltproject.org.evil.example.com/",
        "https://www.nseindia.com/x",
        "file:///c:/x",
        "https://127.0.0.1/",
        "https://[::1]/",
    ],
)
async def test_unlisted_address_is_refused_and_logged(services, url):
    sent = connect(services, ok)
    with pytest.raises(PolicyDenied):
        await services.fetcher.get(url, "gdelt")
    assert not sent
    log = services.store.traces(None, kinds=["outbound"])
    assert log[-1]["status"] == "denied"


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.0.0.8",
        "192.168.1.1",
        "169.254.169.254",
        "::1",
        "fe80::1",
        "::ffff:10.0.0.1",
        "0.0.0.0",
        "100.64.0.1",
    ],
)
async def test_private_addresses_are_refused(services, address):
    assert not public_address(address)

    async def resolver(host):
        return ["93.184.215.14", address]

    sent = connect(services, ok, resolver)
    with pytest.raises(PolicyDenied):
        await services.fetcher.get(URL, "gdelt")
    assert not sent


async def test_every_redirect_is_checked(services):
    def jump(request):
        return httpx.Response(302, headers={"location": "https://internal.example.com/secret"})

    sent = connect(services, jump)
    with pytest.raises(PolicyDenied):
        await services.fetcher.get(URL, "gdelt")
    assert len(sent) == 1


async def test_endless_redirects_stop(services):
    connect(services, lambda r: httpx.Response(302, headers={"location": URL}))
    with pytest.raises(PolicyDenied, match="redirects"):
        await services.fetcher.get(URL, "gdelt")


@pytest.mark.parametrize("declared", [True, False])
async def test_size_is_capped(services, declared):
    async def body():
        for _ in range(20):
            yield b"x" * 1000

    connect(services, lambda r: httpx.Response(200, content=b"x" * 20000 if declared else body()))
    with pytest.raises(TooLarge):
        await services.fetcher.get(URL, "gdelt", max_bytes=5000)


async def test_real_file_type_counts(services):
    head = {"content-type": "application/pdf"}
    connect(services, lambda r: httpx.Response(200, content=b"MZ" + b"\0" * 300, headers=head))
    with pytest.raises(PolicyDenied, match="file type"):
        await services.fetcher.get(URL, "gdelt", accept=("application/pdf",))


async def test_backoff_then_success_and_give_up(services):
    replies = iter([429, 503, 200, 429, 429, 429, 429])
    connect(services, lambda r: httpx.Response(next(replies), text="{}"))
    assert (await services.fetcher.get(URL, "gdelt")).status == 200
    with pytest.raises(RateLimited):
        await services.fetcher.get(URL, "gdelt")


async def test_short_server_fault_is_tried_again(services):
    replies = iter([502, 504, 200, 502, 502, 502, 502])
    sent = connect(services, lambda r: httpx.Response(next(replies), text="{}"))
    assert (await services.fetcher.get(URL, "gdelt")).status == 200
    assert (await services.fetcher.get(URL, "gdelt")).status == 502 and len(sent) == 7


async def test_blocked_site_stays_blocked(services):
    add_site(services)
    sent = connect(services, lambda r: httpx.Response(403))
    for _ in range(3):
        with pytest.raises(PolicyDenied):
            await services.fetcher.get("https://synthetic.example.com/a", "site")
    assert len(sent) == 1


@pytest.mark.parametrize(
    "extra",
    [
        {"params": {"q": "Testbed Synthetic Bearings"}},
        {"params": {"q": "testbed%20synthetic+bearings"}},
        {"params": {"q": "sales 118.4 crore"}},
        {"headers": {"X-Note": "Testbed Synthetic Bearings Pvt Ltd"}},
        {"method": "POST", "data": {"t": "TestbedSyntheticBearings"}},
        {"params": {"q": "Testbed Synthetik Bearings"}},
    ],
)
async def test_confidential_words_never_leave(services, extra):
    sent = connect(services, ok)
    with pytest.raises(PolicyDenied, match="confidential"):
        await services.fetcher.get(URL, "gdelt", terms=Confidential.of(make_profile()), **extra)
    assert not sent


async def test_dummy_key_means_not_configured(services):
    sent = connect(services, ok)
    with pytest.raises(NotConfigured):
        await services.fetcher.get("https://api.openalex.org/works", "openalex")
    assert not sent


async def test_robots_txt_is_obeyed(services, context):
    add_site(services)
    rules = "User-agent: *\nDisallow: /private"
    connect(services, lambda r: httpx.Response(200, text=rules if r.url.path == "/robots.txt" else "page"))
    ctx = context("M02.1", offline=False)
    jobs = [
        FetchJob(
            question="q",
            topic="technology",
            source_id="site",
            url=f"https://synthetic.example.com/{p}",
            company_id="co1",
            run_id="run1",
            synthetic=True,
        )
        for p in ("private/a", "open/a")
    ]
    services.store.add(jobs)
    ctx.services.config.load("sources")["sources"].setdefault("site", services.fetcher.table["sources"]["site"])
    result = await services.registry.get("M02.1").run(None, ctx)
    status = {r.url[-9:]: r.status for r in result.records if isinstance(r, FetchJob)}
    assert status == {"private/a": "denied", "om/open/a": "allowed"}
