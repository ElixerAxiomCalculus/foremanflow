"""Ownership, supply and technology links from synthetic documents."""

import json

import pytest

from app.contracts import Edge, Fact, Firm, IndustryScope, Observation, Peer, RunState, Taxonomy, TechObservation
from app.core.runner import Job, Runner
from app.repository.m10_entity_graph.ownership_linker import related_parties, subsidiaries
from app.repository.m10_entity_graph.supply_chain_graph_builder import buyers_of
from app.repository.m10_entity_graph.technology_graph_builder import combined
from tests.doubles import FakeHub
from tests.fixtures.pdf import Sheet, pdf
from tests.integration.test_finance_extraction import READ, file
from tests.integration.test_scope_and_peers import page

ALPHA, BETA, GAMMA = "Synthetic Alpha Bearings", "Synthetic Beta Bearings", "Synthetic Gamma Steel"
SOLD = f"{GAMMA} supplies {ALPHA}."
SUPPORTED = {SOLD, f"{ALPHA} buys from {GAMMA}.", f"{GAMMA} is a supplier of {ALPHA}."}
MINE = {"company_id": "co1", "run_id": "r1", "synthetic": True}


@pytest.fixture
def desk(make_services):
    services = make_services(models=FakeHub({"company": [ALPHA, BETA, GAMMA], "machine": ["super-finishing machine"]}))
    services.store.save_run(RunState(id="r1", run_id="r1", company_id="co1", synthetic=True, offline=True))
    services.store.add([IndustryScope(product="ball bearings", **MINE)])
    for name in (ALPHA, BETA, GAMMA):
        services.store.add([Firm(firm_id=name.lower().replace(" ", "-"), name=name, synthetic=True)])
    return services


async def go(services, *agents, step=6):
    for agent in agents:
        done = await Runner(services).execute(Job(agent, step), services.store.run("r1"))
        assert done["status"] in ("ok", "partial"), done
    return done


def edges(services, relation, company="co1"):
    return [e for e in services.store.find(Edge, company_id=company, synthetic=True) if e.relation == relation]


def parent_record(name):
    return json.dumps(
        {"data": {"id": "SYNTHETICLEI", "attributes": {"entity": {"legalName": {"name": name}}}}}
    ).encode()


async def test_owners_and_shared_groups(desk):
    for firm in ("synthetic-alpha-bearings", "synthetic-beta-bearings"):
        file(desk, parent_record("Synthetic Holding AG"), firm, "application/json", "lei_parent")
    file(desk, b"not json", "synthetic-gamma-steel", "application/json", "lei_parent")
    done = await go(desk, "M10.2")
    assert done["status"] == "partial" and done["problems"][0]["code"] == "unreadable"
    assert {e.target for e in edges(desk, "parent_of")} == {"synthetic-alpha-bearings", "synthetic-beta-bearings"}
    (pair,) = edges(desk, "same_group")
    assert {pair.source, pair.target} == {"synthetic-alpha-bearings", "synthetic-beta-bearings"}


async def test_the_founders_own_parent_stays_private(desk):
    parent = Fact(
        firm_id="company", subject="p", topic="parent", statement="p", quote="p", source_ref="upload", tier=1,
        values={"value": "Synthetic Holding AG"}, company_id="co1", synthetic=True,
    )  # fmt: skip
    desk.store.add([parent])
    file(desk, parent_record("Synthetic Holding AG"), "synthetic-alpha-bearings", "application/json", "lei_parent")
    await go(desk, "M10.2")
    assert len(edges(desk, "parent_of")) == 2 and len(edges(desk, "same_group")) == 1
    assert [e.target for e in edges(desk, "parent_of", None)] == ["synthetic-alpha-bearings"]
    assert not edges(desk, "same_group", None)


def test_ownership_over_several_steps():
    chain = [("top", "middle"), ("middle", "a"), ("top", "b")]
    found = [Edge(source=s, target=t, relation="parent_of", confidence=1) for s, t in chain]
    assert related_parties(found, {"a", "b"}) == [("a", "b")]
    assert subsidiaries(found) == {"middle": "top", "a": "middle", "b": "top"}


async def test_supply_links_need_a_supporting_sentence(desk):
    peer = Peer(firm_id="synthetic-gamma-steel", name=GAMMA, role="upstream", decision="include", **MINE)
    desk.store.add([peer])
    # The shared-word stand-in cannot tell who supplies whom, so the claim must stand in the text.
    desk.models.entail_pairs = lambda pairs: [0.95 if SOLD in p and h in SUPPORTED else 0.1 for p, h in pairs]
    file(
        desk,
        page(
            "Synthetic notes for readers of this file.",
            f"{GAMMA} supplies {ALPHA}.",
            f"{BETA} attended a supplier meeting near the city of Testville in the spring.",
        ),
        None,
        kind="news",
        tier=2,
    )
    await go(desk, *READ[1:], "M08.5", "M10.3")
    found = edges(desk, "supplies")
    assert [(e.source, e.target) for e in found] == [("synthetic-gamma-steel", "synthetic-alpha-bearings")]
    assert found[0].evidence and found[0].source_ref and buyers_of(found) == {found[0].source: [found[0].target]}
    feeds = {(e.source, e.target) for e in edges(desk, "feeds")}
    assert ("synthetic-gamma-steel", "industry:bearings") in feeds
    before = len(feeds)
    await go(desk, "M10.3", step=7)
    assert len(edges(desk, "feeds")) == before


async def test_supply_reading_without_a_model_is_reported(desk, make_services):
    from app.core.errors import Unavailable

    file(desk, page("Synthetic notes.", f"{GAMMA} supplies {ALPHA}."), None, kind="news")
    await go(desk, *READ[1:], "M08.5")

    def down(*_):
        raise Unavailable("no model")

    desk.models.entities = down
    done = await go(desk, "M10.3")
    assert done["problems"][0]["code"] == "no_model" and not edges(desk, "supplies")


async def test_technology_links(desk):
    quote = "Every raceway passes a super-finishing machine in all plants."
    seen = {"capability": "raceway_super_finishing", "quote": quote, "source_ref": "p. 1", "synthetic": True}
    patent = Fact(
        firm_id="synthetic-alpha-bearings", subject="P1", topic="patent", statement="t", quote="t", source_ref="x",
        tier=1, values={"classes": ["F16C33"]}, synthetic=True,
    )  # fmt: skip
    desk.store.add(
        [
            TechObservation(firm_id="synthetic-alpha-bearings", level=3, score=0.9, **seen),
            TechObservation(firm_id="synthetic-beta-bearings", level=0, score=0.9, **seen),
            TechObservation(firm_id="company", level=2, company_id="co1", **seen),
            Taxonomy(
                capabilities=[{"id": "coatings", "name": "coatings", "cpc": ["F16C"], "terms": []}], label="x", **MINE
            ),
            patent,
        ]
    )  # fmt: skip
    await go(desk, "M10.4")
    node = "technology:raceway_super_finishing"
    assert {(e.source, e.company_id) for e in edges(desk, "uses") if e.target == node} == {
        ("synthetic-alpha-bearings", None),
        ("company", "co1"),
    }
    assert {e.target for e in edges(desk, "made_with")} == {"process:super-finishing-machine"}
    assert ("patent:P1", "technology:coatings") in {(e.source, e.target) for e in edges(desk, "related_to")}
    assert not [e for e in edges(desk, "uses", None) if e.source == "company"]
    assert combined([0.5, 0.5]) == 0.75


def related_party_report():
    sheet = Sheet()
    sheet.title("Notes to the financial statements")
    sheet.line("Note 38: Related party disclosures")
    sheet.line("All amounts are Rs. in crore unless stated otherwise")
    head = ("Particulars", "31 March 2025", "31 March 2024")
    rows = [
        head,
        ("Purchase of goods", "41.20", "38.10"),
        ("Royalty", "3.25", "3.05"),
        ("Sale of products", "12.75", "11.40"),
    ]
    sheet.table(rows, (50, 300, 420, 540))
    return pdf([sheet])


async def test_related_party_lines(desk):
    file(desk, related_party_report(), "synthetic-alpha-bearings")
    await go(desk, *READ, "M12.4")
    found = desk.store.find(Observation, company_id="co1", synthetic=True)
    got = {(o.variable, o.fiscal_year): float(o.value) for o in found if o.variable.startswith("related_party")}
    assert got["related_party:purchases", "FY2025"] == 41.2 and got["related_party:royalties", "FY2024"] == 3.05
    assert got["related_party:sales", "FY2025"] == 12.75 and all(o.provenance.quote for o in found)
