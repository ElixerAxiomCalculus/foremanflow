"""Company facts, technology levels, news and market data on synthetic documents."""

import json
from datetime import date

import pytest

from app.contracts import AnalysisResult, Fact, Firm, IndustryScope, Peer, RunState, Taxonomy, TechObservation
from app.core.runner import Job, Runner
from app.nlp import hub as hub_file
from app.nlp.hub import ModelHub
from tests.conftest import make_profile
from tests.doubles import FakeHub
from tests.integration.test_finance_extraction import RECORDED, file
from tests.integration.test_scope_and_peers import page

READ = ("M08.2", "M08.1", "M08.4", "M08.5")
FIRMS = {"alpha": "Synthetic Alpha Bearings Ltd", "beta": "Synthetic Beta Bearings Ltd"}


@pytest.fixture
def desk(make_services):
    services = make_services(models=FakeHub({"product": ["ball bearings"], "city": ["Testville"]}))
    state = RunState(id="r1", run_id="r1", company_id="co1", synthetic=True, offline=True)
    services.store.save_run(state)
    services.store.add([make_profile(processes=["super finishing"], technology={"inline_inspection": 1})])
    services.store.add([IndustryScope(product="ball bearings", company_id="co1", run_id="r1", synthetic=True)])
    for key, name in FIRMS.items():
        firm = f"synthetic-{key}"
        services.store.add(
            [
                Firm(firm_id=firm, name=name, country="IN", synthetic=True),
                Peer(
                    firm_id=firm,
                    name=name,
                    decision="include",
                    role="leader",
                    company_id="co1",
                    run_id="r1",
                    synthetic=True,
                ),
            ]
        )
    return services, state


async def go(services, state, *agents):
    done = None
    for agent in agents:
        done = await Runner(services).execute(Job(agent, 6), state)
        assert done["status"] in ("ok", "partial"), done
    return done


def facts(services, topic):
    return [f for f in services.store.find(Fact, company_id="co1", run_id="r1", synthetic=True) if f.topic == topic]


def results(services, topic):
    found = services.store.find(AnalysisResult, company_id="co1", run_id="r1", synthetic=True)
    return [r for r in found if r.topic == topic][-1]


def report(*lines):
    return page("Synthetic Alpha Bearings Ltd, notes for readers.", *lines)


async def test_basic_size_reports_partial_data(desk, monkeypatch):
    """Without the model packages the readers say what is missing, and the rest goes on."""
    services, state = desk
    monkeypatch.setattr(hub_file, "installed", lambda: False)
    settings = services.settings.model_copy(update={"small_models_enabled": True})
    services.models = ModelHub(settings, services.config.load("models"))
    lines = ("The company is expanding capacity and investing in a plant.", "Automated inspection is used in-line.")
    file(services, report(*lines), "synthetic-alpha")
    await go(services, state, *READ)
    for agent in ("M13.3", "M14.5"):
        done = await go(services, state, agent)
        assert done["status"] == "partial" and "no_model" in [p["code"] for p in done["problems"]], done
    assert set(services.models.state().values()) == {"not installed"}


async def test_company_facts_have_quotes(desk):
    services, state = desk
    file(
        services,
        report(
            "The firm was established in 1984 and produces ball bearings at its plant in Testville.",
            "It is a subsidiary of Synthetic Holding Group.",
            "Installed capacity is 12.5 million bearings a year at three modern plants.",
            "Capacity utilisation of 82 % was reached.",
            "All plants are certified to ISO 9001:2015 and IATF 16949.",
            "There was no recall during the year.",
            "The company is expanding capacity and investing in a plant.",
        ),
        "synthetic-alpha",
        tier=2,
    )
    await go(services, state, *READ, "M13.1", "M13.2", "M13.3", "M13.4")
    assert facts(services, "founded")[0].subject == "1984"
    assert "Synthetic Holding Group" in facts(services, "parent")[0].subject
    assert facts(services, "product")[0].subject == "ball bearings"
    assert facts(services, "location")[0].subject == "Testville"
    assert facts(services, "capacity")[0].values == {"value": 12_500_000.0, "unit": "pieces"}
    assert facts(services, "utilisation")[0].values["value"] == 82.0
    assert facts(services, "plants")[0].values["value"] == 3
    assert {f.subject for f in facts(services, "certificate")} == {"ISO 9001:2015", "IATF 16949"}
    assert not facts(services, "quality_issue")
    assert facts(services, "strategy")[0].subject == "expansion"
    everything = services.store.find(Fact, company_id="co1", run_id="r1", synthetic=True)
    assert all(f.quote and f.source_ref and f.firm_id == "synthetic-alpha" for f in everything)
    before = len(everything)
    await go(services, state, "M13.1", "M13.2", "M13.3", "M13.4")
    assert len(services.store.find(Fact, company_id="co1", run_id="r1", synthetic=True)) == before


async def test_technology_levels_and_gaps(desk):
    services, state = desk
    file(services, (RECORDED / "epo_ops.xml").read_bytes(), "synthetic-alpha", "application/xml", "patents", tier=1)
    file(
        services,
        report(
            "The company uses in-line automated inspection across all its plants or main product lines.",
            "It does not use ceramic (hybrid) rolling elements.",
        ),
        "synthetic-alpha",
        tier=2,
    )
    await go(services, state, *READ, "M14.2", "M14.1", "M14.5", "M18.1", "M18.2")
    patents = facts(services, "patent")
    assert patents and len({f.values["family"] for f in patents}) == len(patents)
    profile = facts(services, "patent_profile")[0]
    assert sum(profile.values["shares"].values()) == pytest.approx(1, abs=1e-5)
    taxonomy = services.store.find(Taxonomy, company_id="co1", run_id="r1", synthetic=True)[-1]
    assert taxonomy.label == "unapproved list" and not taxonomy.approved
    seen = services.store.find(TechObservation, company_id="co1", run_id="r1", synthetic=True)
    levels = {(o.firm_id, o.capability): o.level for o in seen}
    assert levels["synthetic-alpha", "inline_inspection"] == 3
    assert levels["synthetic-alpha", "ceramic_hybrid_balls"] == 0
    assert levels["synthetic-alpha", "sensor_bearings"] == 1
    assert levels["company", "inline_inspection"] == 1 and levels["company", "raceway_super_finishing"] == 2
    assert all(o.quote and o.source_ref for o in seen)
    assert all(o.company_id == "co1" for o in seen if o.firm_id == "company")
    maturity = results(services, "maturity")
    alpha = maturity.values["firms"]["synthetic-alpha"]
    assert (alpha["low"], alpha["high"]) == pytest.approx((0.2, 0.65)) and alpha["coverage"] == pytest.approx(0.55)
    beta = maturity.values["firms"]["synthetic-beta"]
    assert (beta["low"], beta["high"], beta["coverage"]) == pytest.approx((0, 1, 0))
    assert maturity.values["label"] == "unapproved list" and maturity.warnings
    gaps = results(services, "capability_gaps")
    first = gaps.values["gaps"][0]
    assert (first["capability"], first["state"], first["leader"]) == ("inline_inspection", "behind", 3)
    assert gaps.values["against"]["synthetic-alpha"] == "not separable"
    assert gaps.values["evidence"][0]["quote"]


async def test_no_evidence_is_not_a_score(make_services):
    services = make_services()
    state = RunState(id="r1", run_id="r1", company_id="co1", synthetic=True, offline=True)
    services.store.save_run(state)
    done = await go(services, state, "M14.1", "M18.1", "M18.2")
    assert done["problems"][0]["code"] == "missing_input"


def gdelt(*rows):
    keys = ("title", "url", "domain", "seendate")
    return json.dumps({"articles": [dict(zip(keys, r, strict=True)) for r in rows]}).encode()


async def test_news_is_merged_classed_linked_and_rated(desk):
    services, state = desk
    title = "Synthetic Alpha Bearings is expanding capacity and investing in a plant"
    data = gdelt(
        (title, "https://one.example/a", "one.example", "20261201T100000Z"),
        (title + " today", "https://two.example/b", "two.example", "20261202T100000Z"),
        (
            "Synthetic Beta Bearings is launching a new product",
            "https://one.example/c",
            "one.example",
            "20261203T100000Z",
        ),
        ("Local team wins match", "https://one.example/d", "one.example", "20261203T100000Z"),
    )
    file(services, data, None, "application/json", "news_index", tier=3)
    await go(services, state, "M15.1", "M15.2")
    events = {f.firm_id: f for f in facts(services, "event")}
    assert set(events) == {"synthetic-alpha", "synthetic-beta"} or len(events) == 2
    alpha = next(f for f in events.values() if "Alpha" in f.quote)
    beta = next(f for f in events.values() if "Beta" in f.quote)
    assert (alpha.subject, alpha.values["status"], alpha.dated) == ("expansion", "two sources", date(2026, 12, 1))
    assert (beta.subject, beta.values["status"]) == ("product_launch", "single source")
    assert alpha.confidence > beta.confidence and alpha.source_ref.startswith("https://")
    assert len(alpha.quote) <= 240


async def test_series_papers_trade_and_market(desk):
    services, state = desk
    more = {"mime": "application/json", "tier": 1}
    file(services, (RECORDED / "world_bank.json").read_bytes(), None, kind="price_series", **more)
    file(services, (RECORDED / "comtrade.json").read_bytes(), None, kind="trade_data", **more)
    counts = {"group_by": [{"key": str(y), "count": 10 + 3 * (y - 2015)} for y in range(2015, 2027)], "results": []}
    file(services, json.dumps(counts).encode(), None, kind="papers", **more)
    lines = (
        "The India bearings market size was Rs. 12,000 crore in 2024.",
        "Another study puts the India bearings market size at Rs. 15,000 crore in 2024.",
        "The global bearings market is projected to reach USD 200 billion by 2030.",
        "The customs duty on steel rings was raised.",
    )
    file(services, page(*lines), None, kind="market_report", tier=3)
    await go(services, state, *READ, "M14.3", "M15.3", "M15.4", "M15.5")
    index = facts(services, "price_index")[0]
    assert index.values["changes"]["2023"] == pytest.approx(5.0820, abs=1e-3)
    trade = facts(services, "trade")[0]
    assert trade.values["year"] == 2022 and trade.values["flow"] == "exports"
    papers = facts(services, "papers")[0]
    assert papers.values["trend"] == "increasing" and "2026" not in papers.values["counts"]
    sized = facts(services, "market_size")[0]
    assert (sized.values["low"], sized.values["high"], sized.values["estimates"]) == (12000.0, 15000.0, 2)
    assert facts(services, "policy")[0].subject == "duty"


async def test_specifications_and_standards(desk):
    services, state = desk
    from tests.fixtures.pdf import Sheet, pdf

    sheet = Sheet()
    sheet.line("Product datasheet: deep groove ball bearings to ISO 15:2017")
    sheet.line("Dimensions comply with ISO 15:2017 and IS 6455.")
    sheet.table(
        [
            ["Designation", "Bore (mm)", "Outer diameter (mm)", "Width (mm)", "Dynamic load rating (N)"],
            ["SYN 6205", "25", "52", "15", "14,000"],
            ["SYN 6206", "30", "62", "16", "19,500"],
        ],
        [50, 130, 200, 310, 390, 540],
    )
    file(services, pdf([sheet]), "synthetic-alpha", kind="datasheet", tier=2)
    await go(services, state, *READ, "M14.4", "M14.6")
    rows = {f.subject: f.values for f in facts(services, "specification")}
    assert rows["SYN 6205"]["bore"] == {"value": 25.0, "unit": "mm"}
    assert rows["SYN 6206"]["dynamic_load"] == {"value": 19.5, "unit": "kN"}
    assert {"ISO 15:2017", "IS 6455"} <= {f.subject for f in facts(services, "standard")}


async def test_broken_files_are_reported(desk):
    services, state = desk
    for kind, agent in (("patents", "M14.2"), ("papers", "M14.3"), ("price_series", "M15.4"), ("trade_data", "M15.5")):
        file(services, b"<not valid", "synthetic-alpha", "application/json", kind)
        done = await Runner(services).execute(Job(agent, 6), state)
        assert done["problems"][0]["code"] == "unreadable" and done["count"] == 0, done


async def test_a_long_document_has_a_bounded_number_of_checks(desk, monkeypatch):
    services, state = desk
    lines = [f"Plant number {n} uses heat treatment for its ball bearings." for n in range(1, 101)]
    file(services, report(*lines), "synthetic-alpha", tier=2)
    asked = []
    entail = services.models.entail
    monkeypatch.setattr(services.models, "entail", lambda text, claims: asked.append(text) or entail(text, claims))
    await go(services, state, *READ)
    done = await go(services, state, "M14.5")
    assert len(asked) == 60
    assert [p["code"] for p in done["problems"]] == ["long_document"]
