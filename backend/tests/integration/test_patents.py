"""Patent facts from EPO answers; every firm here is synthetic."""

from datetime import timedelta
from pathlib import Path

import pytest

from app.acquisition.m07_fetch.change_watcher import due_for_check
from app.analysis.m18_technology.emergence_tracker import yearly_series
from app.contracts import Fact, Firm, RawDocument, RunState, new_id
from app.core.runner import Job, Runner
from app.repository.vault import save_raw

REPLY = (Path(__file__).parents[1] / "fixtures" / "recorded" / "epo_ops.xml").read_bytes()
EMPTY = b"<fault xmlns='http://ops.epo.org'><code>SERVER.EntityNotFound</code></fault>"


def keep(services, data, firm="alpha"):
    file = RawDocument(
        id=new_id(),
        firm_id=firm,
        origin="synthetic answer",
        fetched_at=services.clock.now(),
        sha256=save_raw(services.settings, data),
        size=len(data),
        mime="application/exchange+xml",
        doc_type="patents",
    )
    services.store.add([file])


async def read(services, run="r1"):
    state = RunState(id=run, run_id=run, company_id="co1", offline=True)
    services.store.save_run(state)
    return await Runner(services).execute(Job("M14.2", 6), state)


def facts(services, topic):
    return [f for f in services.store.find(Fact, company_id="co1", synthetic=False) if f.topic == topic]


def with_firm(make_services, name="Synthetic Alpha Bearings Pvt Ltd"):
    services = make_services()
    services.store.add([Firm(firm_id="alpha", name=name)])
    return services


async def test_only_patents_of_the_firm_count_once_for_each_invention(make_services):
    services = with_firm(make_services)
    keep(services, REPLY)
    assert (await read(services))["status"] == "ok"
    patents, profile = facts(services, "patent"), facts(services, "patent_profile")[0]
    assert {f.values["family"] for f in patents} == {"90000001", "90000002", "90000003"}
    first = next(f for f in patents if f.values["family"] == "90000001")
    assert first.values["numbers"] == ["EP9000001A1", "US9000001A1"] and first.dated.isoformat() == "2023-06-14"
    assert first.source_ref == "EPO OPS EP9000001A1"
    assert (profile.values["families"], profile.values["hits"], profile.values["complete"]) == (3, 5, True)


@pytest.mark.parametrize(("hits", "expected"), [(b"5", {"patents: bearings"}), (b"900", set())])
async def test_portfolio_read_in_part_gives_no_yearly_trend(make_services, hits, expected):
    services = with_firm(make_services)
    keep(services, REPLY.replace(b'count="5"', b'count="' + hits + b'"'))
    await read(services)
    both = facts(services, "patent") + facts(services, "patent_profile")
    assert set(yearly_series(both, [{"name": "bearings", "cpc": ["F16C"]}], 2026)) == expected


async def test_new_application_without_a_cooperative_class_uses_the_international_one(make_services):
    services = with_firm(make_services)
    keep(services, REPLY)
    await read(services)
    new = next(f for f in facts(services, "patent") if f.values["family"] == "90000003")
    assert new.values["classes"] == ["F16C33"]


async def test_pages_and_later_answers_extend_the_portfolio_without_double_counting(make_services):
    services = with_firm(make_services)
    more = REPLY.replace(b"90000002", b"90000009").replace(b"US", b"JP")
    keep(services, REPLY)
    keep(services, more)
    await read(services)
    patents, profiles = facts(services, "patent"), facts(services, "patent_profile")
    assert len(patents) == 4 and len(profiles) == 1 and profiles[0].values["families"] == 4
    numbers = next(f for f in patents if f.values["family"] == "90000001").values["numbers"]
    assert numbers == ["EP9000001A1", "JP9000001A1", "US9000001A1"]
    await read(services, "r2")
    assert len(facts(services, "patent")) == 4 and len(facts(services, "patent_profile")) == 1
    keep(services, REPLY.replace(b"90000003", b"90000008"))
    await read(services, "r3")
    assert len(facts(services, "patent")) == 5
    assert [p.values["families"] for p in facts(services, "patent_profile")] == [5]


async def test_firm_without_patents_stays_unknown(make_services):
    services = with_firm(make_services, "Synthetic Gamma Ltd")
    assert (await read(services))["problems"]
    keep(services, EMPTY)
    keep(services, REPLY)
    done = await read(services, "r2")
    assert [p["code"] for p in done["problems"]] == ["no_match"]
    assert facts(services, "patent") == facts(services, "patent_profile") == []


async def test_broken_file_is_reported(make_services):
    services = with_firm(make_services)
    keep(services, b"not xml")
    assert [p["code"] for p in (await read(services))["problems"]] == ["unreadable"]


def test_stored_answer_is_not_asked_again_without_a_login(make_services):
    services = with_firm(make_services)
    keep(services, REPLY)
    file = services.store.find(RawDocument, synthetic=False)[0]
    file = file.model_copy(update={"origin": "https://ops.epo.org/x", "headers": {"content-type": "application/xml"}})
    later = services.clock.now() + timedelta(days=400)
    assert due_for_check([file], later, 30) == []
    assert due_for_check([file.model_copy(update={"doc_type": "news"})], later, 30)
