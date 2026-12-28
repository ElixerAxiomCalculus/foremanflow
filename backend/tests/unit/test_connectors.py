"""Connectors against recorded replies. See fixtures/recorded/README.md for their origin."""

import json
from datetime import timedelta
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr

from app.acquisition.m07_fetch.connectors import epo_ops
from app.contracts import FetchJob, Firm, GapList, Peer, RawDocument, RunState
from app.core.context import Context
from app.core.runner import Job, Runner
from tests.web import connect

RECORDED = Path(__file__).parents[1] / "fixtures" / "recorded"
KEYS = {
    k: SecretStr("test-only")
    for k in (
        "sec_contact_name",
        "sec_contact_email",
        "epo_ops_key",
        "epo_ops_secret",
        "openalex_api_key",
        "comtrade_api_key",
    )
}
FILES = {
    "data.sec.gov": "sec_edgar.json",
    "api.openalex.org": "openalex.json",
    "api.gdeltproject.org": "gdelt.json",
    "api.worldbank.org": "world_bank.json",
    "api.gleif.org": "gleif.json",
    "comtradeapi.un.org": "comtrade.json",
}


def replay(request: httpx.Request) -> httpx.Response:
    if request.url.path.endswith("/accesstoken"):
        return httpx.Response(200, json={"access_token": "session-pass-9", "expires_in": "1199"})
    if request.url.host == "ops.epo.org":
        head = {"content-type": "application/exchange+xml", "x-registeredquotaperweek-used": "5000"}
        return httpx.Response(200, content=(RECORDED / "epo_ops.xml").read_bytes(), headers=head)
    head = {"content-type": "application/json", "x-ratelimit-cost-usd": "0.001"}
    return httpx.Response(200, content=(RECORDED / FILES[request.url.host]).read_bytes(), headers=head)


@pytest.fixture
def online(make_services):
    epo_ops._token.clear()
    epo_ops._next.clear()
    services = make_services(settings=KEYS)
    state = RunState(id="r1", run_id="r1", company_id="co1", synthetic=True, offline=False)
    services.store.save_run(state)
    firm = Firm(
        firm_id="alpha", name="Synthetic Alpha Bearings", country="IN", identifiers={"cik": "9999999"}, synthetic=True
    )
    peer = Peer(
        firm_id="alpha",
        name=firm.name,
        decision="include",
        reason="test",
        company_id="co1",
        run_id="r1",
        synthetic=True,
    )
    services.store.add([firm, peer])
    return services, state


def ctx_of(services, agent_id):
    return Context(services, services.registry.get(agent_id).manifest, "co1", "run1", synthetic=True, offline=False)


async def step4(services, state, loop=0):
    out = {}
    for agent in ("M06.1", "M06.2", "M06.3", "M02.1", "M06.4", "M07.1"):
        out[agent] = await Runner(services).execute(Job(agent, 4, loop), state)
        assert out[agent]["status"] in ("ok", "partial"), out[agent]
    return out


async def test_same_request_twice_causes_no_second_download(online):
    services, state = online
    sent = connect(services, replay)
    await step4(services, state)
    first = len(sent)
    assert first >= 6
    files = services.store.find(RawDocument, synthetic=True)
    assert {f.doc_type for f in files} >= {"xbrl_facts", "patents", "news_index", "lei_records", "price_series"}
    second = RunState(id="r2", run_id="r2", company_id="co1", synthetic=True, offline=False)
    services.store.save_run(second)
    peer = services.store.find(Peer, company_id="co1", run_id="r1", synthetic=True)[0]
    services.store.add([peer.model_copy(update={"id": "peer2", "run_id": "r2"})])
    await step4(services, second)
    assert len(sent) == first


async def test_printed_report_does_not_replace_the_tagged_filing(online):
    services, state = online
    report = RawDocument(
        firm_id="alpha",
        doc_type="annual_report",
        sha256="0" * 64,
        origin="synthetic report",
        fetched_at=services.clock.now(),
        mime="text/html",
        size=1,
        synthetic=True,
    )
    services.store.add([report])
    await Runner(services).execute(Job("M06.1", 4), state)
    gaps = services.store.find(GapList, run_id="r1", synthetic=True)[-1]
    assert "finance:alpha" in gaps.missing


async def test_duplicate_jobs_in_one_run_are_merged(online):
    services, _ = online
    url = "https://api.worldbank.org/v2/country/IND/indicator/X"
    jobs = [
        FetchJob(
            question="q",
            topic="prices",
            source_id="world_bank",
            url=u,
            params=p,
            status="allowed",
            company_id="co1",
            run_id="run1",
            synthetic=True,
        )
        for u, p in ((url, {"a": "1", "b": "2"}), (url + "?b=2&a=1", {}), (url, {"a": "2"}))
    ]
    services.store.add(jobs)
    result = await services.registry.get("M06.4").run(None, ctx_of(services, "M06.4"))
    assert [j.status for j in result.records] == ["merged"]


async def test_keys_never_reach_the_repository(online):
    services, state = online
    connect(services, replay)
    await step4(services, state)
    stored = json.dumps([f.model_dump(mode="json") for f in services.store.find(RawDocument, synthetic=True)])
    stored += json.dumps(services.store.traces(None, kinds=["outbound"]), default=str)
    assert "test-only" not in stored and "session-pass-9" not in stored


async def test_epo_signs_in_once_and_counts_the_quota(online):
    services, _ = online
    sent = connect(services, replay)
    ctx = ctx_of(services, "M07.1")
    for _ in range(2):
        got = await epo_ops.fetch(
            ctx, "https://ops.epo.org/3.2/rest-services/published-data/search/biblio", {"q": 'pa="x"'}
        )
    assert got.status == 200
    assert sum(r.url.path.endswith("accesstoken") for r in sent) == 1
    assert sent[-1].headers["authorization"] == "Bearer session-pass-9"
    assert services.store.counter(epo_ops.quota_key(ctx)) >= 5000


EPO = "https://ops.epo.org/3.2/rest-services/published-data/search/biblio"


async def test_epo_search_leaves_out_the_legal_form(online):
    services, state = online
    firm = services.store.find(Firm, synthetic=True)[0]
    services.store.add([firm.revise(name="Synthetic Alpha Bearings Pvt. Ltd.")])
    sent = connect(services, replay)
    await step4(services, state)
    asked = [r.url.params for r in sent if r.url.path.endswith("/search/biblio")]
    assert [(p["q"], p["Range"]) for p in asked] == [('pa="synthetic alpha bearings"', "1-100")]


async def test_epo_reads_further_pages_up_to_the_limit(online):
    services, state = online

    def many(request):
        answer = replay(request)
        if not request.url.path.endswith("/search/biblio"):
            return answer
        body = answer.content.replace(b'total-result-count="5"', b'total-result-count="31829"')
        return httpx.Response(200, content=body + b"<!-- " + request.url.params["Range"].encode() + b" -->")

    sent = connect(services, many)
    await step4(services, state)
    asked = [r.url.params["Range"] for r in sent if r.url.path.endswith("/search/biblio")]
    assert asked == ["1-100", "101-200"]
    assert sum(f.doc_type == "patents" for f in services.store.find(RawDocument, synthetic=True)) == 2
    assert epo_ops.further_ranges(b'total-result-count="150"', 5) == ["101-150"]
    assert epo_ops.further_ranges(b'total-result-count="100"', 5) == epo_ops.further_ranges(b"", 5) == []


async def test_epo_answer_without_patents_is_no_fault_of_the_source(online):
    services, state = online
    empty = b"<fault xmlns='http://ops.epo.org'><code>SERVER.EntityNotFound</code></fault>"

    def nothing(request):
        found = request.url.path.endswith("/search/biblio")
        return httpx.Response(404, content=empty) if found else replay(request)

    connect(services, nothing)
    await step4(services, state)
    assert [f.doc_type for f in services.store.find(RawDocument, synthetic=True)].count("patents") == 1
    assert services.store.counter("bad:epo_ops") == 0


async def test_epo_waits_as_long_as_the_source_asks(online, monkeypatch):
    services, _ = online
    waits = []

    async def sleep(seconds):
        waits.append(seconds)

    def busy(request):
        answer = replay(request)
        answer.headers["x-throttling-control"] = "overloaded (images=green:50, search=green:5)"
        return answer

    connect(services, busy)
    ctx = ctx_of(services, "M07.1")
    monkeypatch.setattr(epo_ops.asyncio, "sleep", sleep)
    for _ in range(2):
        await epo_ops.fetch(ctx, EPO, {"q": 'pa="x"'})
    assert max(waits) == pytest.approx(12, abs=1)


async def test_used_up_budgets_stop_requests(online):
    from app.acquisition.m07_fetch.connectors import openalex
    from app.core.errors import RateLimited

    services, _ = online
    sent = connect(services, replay)
    ctx = ctx_of(services, "M07.1")
    services.store.count_up(epo_ops.quota_key(ctx), 4e9)
    services.store.count_up(f"openalex_usd:{ctx.clock.today().isoformat()}", 1.0)
    for connector in (epo_ops, openalex):
        with pytest.raises(RateLimited):
            await connector.fetch(ctx, "https://api.openalex.org/works", {})
    assert not sent


async def test_a_failing_source_does_not_stop_the_others(online):
    services, state = online

    def broken(request):
        return httpx.Response(500) if request.url.host == "api.gleif.org" else replay(request)

    connect(services, broken)
    out = await step4(services, state)
    assert out["M07.1"]["status"] == "partial"
    kinds = {f.doc_type for f in services.store.find(RawDocument, synthetic=True)}
    assert "lei_records" not in kinds and "price_series" in kinds


async def test_without_keys_only_open_sources_are_used(make_services):
    services = make_services()
    state = RunState(id="r1", run_id="r1", company_id="co1", synthetic=True, offline=False)
    services.store.save_run(state)
    services.store.add(
        [
            Firm(firm_id="alpha", name="Synthetic Alpha Bearings", country="IN", synthetic=True),
            Peer(
                firm_id="alpha",
                name="Synthetic Alpha Bearings",
                decision="include",
                reason="t",
                company_id="co1",
                run_id="r1",
                synthetic=True,
            ),
        ]
    )
    sent = connect(services, replay)
    await step4(services, state)
    assert {r.url.host for r in sent} == {"api.gdeltproject.org", "api.worldbank.org", "api.gleif.org"}
    jobs = services.store.find(FetchJob, company_id="co1", run_id="r1", synthetic=True)
    assert {j.topic for j in jobs if j.status == "not_configured"} >= {"finance", "patents"}


async def test_change_watcher_keeps_the_old_version(online):
    from app.repository.vault import read_raw, save_raw

    services, _ = online
    old, new = b"<p>one two three four five six</p>", b"<p>entirely different words appear on this page now</p>"
    now = services.clock.now()
    file = RawDocument(
        origin="https://api.gleif.org/x",
        fetched_at=now - timedelta(days=60),
        sha256=save_raw(services.settings, old),
        size=len(old),
        mime="text/html",
        headers={"etag": "v1"},
        options={"source_id": "gleif"},
        synthetic=True,
    )
    services.store.add([file])
    sent = connect(services, lambda r: httpx.Response(200, content=new))
    result = await services.registry.get("M07.5").run(None, ctx_of(services, "M07.5"))
    assert sent[0].headers["if-none-match"] == "v1"
    fresh = result.records[0]
    assert fresh.supersedes == file.id and read_raw(services.settings, fresh.sha256) == new
    assert read_raw(services.settings, file.sha256) == old
