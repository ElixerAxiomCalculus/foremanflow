"""Steps 2 and 3 on synthetic firms: codes, variables, candidates and evidence."""

import pytest

from app.contracts import (
    CoverageReport,
    Firm,
    IndustryScope,
    Peer,
    QualityFlag,
    ResearchBrief,
    RunState,
    VariableSet,
)
from app.control.m01_orchestrator.approval_gatekeeper import c1_view, c2_view
from app.core.context import Context
from app.core.runner import Job, Runner
from app.intake.m04_scoping.industry_code_mapper import hs_lookup, naics_lookup
from app.intake.m04_scoping.product_classifier import fitting, parse_market, parse_process, parse_product
from app.intake.m04_scoping.sbu_splitter import detect_segments
from app.intake.m04_scoping.variable_set_selector import published_share, sample_size_rule, screen
from app.intake.m05_peer_discovery.candidate_finder import mentions
from app.intake.m05_peer_discovery.evidence_verifier import decide
from app.nlp.thresholds import Band
from tests.conftest import make_profile
from tests.fixtures.pdf import Sheet, pdf
from tests.fixtures.synthetic import industry, panel_csv
from tests.integration.test_finance_extraction import file

STEP2 = ("M04.1", "M04.2", "M04.3", "M04.4", "M04.5")
STEP3 = ("M08.2", "M08.1", "M08.4", "M08.5", "M05.1", "M10.1", "M05.2", "M05.3", "M05.4", "M05.5")
PEERS = """firm,country,cin,lei,cik,codes,description,source
Synthetic Maker Ltd,IN,CIN1,,,2814,The company manufactures ball bearings.,synthetic list
Synthetic Trader Ltd,IN,,,,2814,The company does not manufacture bearings; it imports them.,synthetic list
Synthetic Steel Ltd,IN,,,,2410,Makes alloy bars and rods.,synthetic list
Synthetic Maker Limited,IN,CIN1,,,2814,,synthetic list
"""


@pytest.fixture
def desk(make_services):
    services = make_services()
    state = RunState(id="r1", run_id="r1", company_id="co1", synthetic=True, offline=True)
    services.store.save_run(state)
    services.store.add([make_profile(processes=["super finishing"], markets=["Automotive"])])
    return services, state


async def go(services, state, agents):
    for agent in agents:
        done = await Runner(services).execute(Job(agent, 3), state)
        assert done["status"] in ("ok", "partial"), done


def page(*lines):
    sheet = Sheet()
    for line in lines:
        sheet.line(line)
    return pdf([sheet])


def last(services, kind):
    return services.store.find(kind, company_id="co1", run_id="r1", synthetic=True)[-1]


async def test_scope_is_proposed_with_codes_and_questions(desk):
    services, state = desk
    await go(services, state, STEP2)
    scope = last(services, IndustryScope)
    assert (scope.product, scope.process, scope.market) == ("ball bearings", "super-finishing", "automotive")
    assert {c.system: c.code for c in scope.codes}["HS"] == "848210"
    variables = last(services, VariableSet)
    assert variables.inputs == ["materials_cost", "employee_cost", "net_fixed_assets", "power_fuel"]
    assert "unchecked" in variables.warnings[0]
    assert "ball bearings" in last(services, ResearchBrief).questions["technology"][0]
    ctx = Context(services, services.registry.get("M01.4").manifest, "co1", "r1", synthetic=True)
    view = c1_view(ctx)
    assert view["thresholds_calibrated"] is False and view["scope"]["codes"]


async def test_peers_need_evidence(desk):
    services, state = desk
    file(services, PEERS.encode(), mime="text/csv", kind="peer_list")
    file(
        services,
        page("About the firm.", "The company manufactures ball bearings at two plants."),
        "synthetic-page-firm",
    )
    file(services, page("Quarterly notes.", "The canteen was painted."), "synthetic-quiet-firm")
    news = page("Synthetic Rumour Ltd manufactures ball bearings.", "More on Synthetic Rumour Ltd follows.")
    file(services, news, None, kind="news", tier=3)
    file(services, page("Synthetic Rumour Ltd manufactures ball bearings, it is said."), None, kind="news", tier=3)
    await go(services, state, STEP2 + STEP3)
    peers = {p.firm_id: p for p in services.store.find(Peer, company_id="co1", run_id="r1", synthetic=True)}
    decisions = {k: p.decision for k, p in peers.items()}
    assert decisions["synthetic-maker-ltd"] == "include" and decisions["synthetic-page-firm"] == "include"
    assert decisions["synthetic-trader-ltd"] == "exclude" and decisions["synthetic-quiet-firm"] == "exclude"
    assert decisions["synthetic-rumour-ltd"] == "exclude" and "official" in peers["synthetic-rumour-ltd"].reason
    assert "same company" in peers["synthetic-maker-limited"].reason
    for peer in peers.values():
        if peer.decision == "include":
            assert any(int(e.tier) <= 2 and e.quote and e.source_ref for e in peer.evidence)
    ctx = Context(services, services.registry.get("M01.4").manifest, "co1", "r1", synthetic=True)
    assert c2_view(ctx)["without_evidence"] == []


async def test_panel_firms_get_roles_and_audit(desk):
    services, state = desk
    document = file(services, panel_csv(industry(12)), mime="text/csv", kind="panel_template")
    done = await Runner(services).execute(Job("M07.4", 0, params={"document_id": document.id}), state)
    assert done["count"] > 500
    await go(services, state, ("M04.1", "M04.2", "M04.4", "M05.1", "M10.1", "M05.2", "M05.3", "M05.4", "M05.5"))
    peers = services.store.find(Peer, company_id="co1", run_id="r1", synthetic=True)
    assert len(peers) == 12 and all(p.decision == "include" and "by the user" in p.reason for p in peers)
    roles = [p.role for p in peers]
    assert roles.count("leader") == 3 and roles.count("small") == 3
    variables = last(services, VariableSet)
    assert variables.vif and "rule R7 asks for at least 15" in variables.warnings[0]
    assert last(services, CoverageReport).firms_complete == 12
    assert all(f.check in ("odd_peer", "leave_one_out") for f in services.store.find(QualityFlag, run_id="r1"))


async def test_unpublished_variable_is_replaced(desk):
    services, state = desk
    rows = [{k: v for k, v in r.items() if k != "power_fuel" or i < 2} for i, r in enumerate(industry(8))]
    document = file(services, panel_csv(rows), mime="text/csv", kind="panel_template")
    await Runner(services).execute(Job("M07.4", 0, params={"document_id": document.id}), state)
    await go(services, state, ("M04.4",))
    variables = last(services, VariableSet)
    assert "power_fuel" in variables.dropped and "other_expenses" in variables.inputs


def test_far_codes_are_not_suggested():
    """The scores are those of the real models for these products."""
    limits = Band(accept=0.55, reject=0.35)
    assert fitting([("2814", 0.951), ("2816", 0.227), ("2220", 0.123)], limits, 0.03) == ([("2814", 0.951)], True)
    assert fitting([("2100", 0.464), ("2220", 0.035)], limits, 0.03) == ([("2100", 0.464)], False)
    assert fitting([("2816", 0.001), ("2812", 0.0), ("2811", 0.0)], limits, 0.03) == ([], False)
    assert fitting([("2593", 0.6), ("2822", 0.59)], limits, 0.03) == ([("2593", 0.6), ("2822", 0.59)], False)


def test_parsers():
    assert parse_product(["Manufacturer of Ball Bearings"]) == "ball bearings"
    assert parse_process(["Super finishing", "Grinding", "dancing"], ["grinding", "super-finishing"]) == [
        "super-finishing",
        "grinding",
    ]
    assert parse_market(["AUTOMOTIVE"], ["automotive"]) == ["automotive"]


@pytest.mark.parametrize(
    ("product", "hs", "naics"),
    [
        ("ball bearings", "848210", "332991"),
        ("tapered roller bearings", "848220", "332991"),
        ("needle bearings", "848240", "332991"),
        ("gears", "8483", None),
        ("industrial valves", "8481", "332911"),
    ],
)
def test_code_lookup(services, product, hs, naics):
    table = services.config.load("scope/codes")
    assert hs_lookup(product, table["HS"], None)[0][0] == hs
    if naics:
        assert naics_lookup(product, table["NAICS"], None)[0][0] == naics


def test_selection_rules():
    cells = {("a", "FY1"): {"x": 1.0, "y": 2.0}, ("b", "FY1"): {"x": 1.0}}
    assert published_share(cells, ["x", "y"]) == {"x": 1.0, "y": 0.5}
    assert sample_size_rule(14, 4, 1) and sample_size_rule(15, 4, 1) is None
    import numpy as np

    rng = np.random.default_rng(1)
    same = rng.lognormal(0, 0.3, 40)
    table = {
        (str(i), "F"): {"a": same[i], "b": same[i] * 2 * rng.lognormal(0, 0.001), "c": rng.lognormal(), "y": 1.0}
        for i in range(40)
    }
    vif, pairs = screen(table, ["a", "b", "c"], "y")
    assert vif["a"] > 100 and vif["c"] < 2 and abs(pairs[0][2]) > 0.99


def test_evidence_needs_an_official_source():
    from app.contracts import Evidence

    cut = Band(0.8, 0.3)

    def one(score, tier):
        return [Evidence(quote="q", source_ref="s", tier=tier, score=score)]

    assert decide(one(0.95, 2), cut)[0] == "include" and decide(one(0.99, 3), cut)[0] == "exclude"
    assert (
        decide(one(0.5, 1), cut)[0] == "review"
        and decide(one(0.1, 1), cut)[0] == "exclude"
        and decide([], cut)[0] == "exclude"
    )


def test_unknown_names_are_counted():
    firm = Firm(firm_id="synthetic-alpha-ltd", name="Synthetic Alpha Ltd")
    known, fresh = mentions(["Synthetic Alpha Ltd and Synthetic Beta Limited met."], [firm])
    assert known == {"synthetic-alpha-ltd": 1} and fresh == {"Synthetic Beta Limited": 1}


def test_segments_from_the_profile():
    from app.contracts import Figure

    base = {"unit": "INR crore", "currency": "INR"}
    figures = [
        Figure(field_id="segment_sales:bearings", value="80", period="FY2025", **base),
        Figure(field_id="segment_sales:seals", value="20", period="FY2025", **base),
        Figure(field_id="segment_sales:seals", value="99", period="FY2024", **base),
    ]
    assert detect_segments(make_profile(figures=figures), "INR crore") == {"bearings": 80.0, "seals": 20.0}


@pytest.mark.models
def test_real_entailment_on_golden_sentences(real_hub):
    """Synthetic golden examples for the makes-the-product check."""

    golden = [
        ("The firm manufactures deep groove ball bearings at its plant.", True),
        ("Our two factories produce ball bearings for motor makers.", True),
        ("Ball bearings are the main product we make.", True),
        ("The firm is a trader and importer of ball bearings.", False),
        ("The firm buys ball bearings for its electric motors.", False),
        ("The firm does not make bearings.", False),
        ("The canteen was painted last year.", False),
    ]
    scores = real_hub.entail_pairs([(t, "This company manufactures ball bearings.") for t, _ in golden])
    cut = Band(0.8, 0.3)
    assert [cut.decide(s) == "accept" for s in scores] == [y for _, y in golden], scores


@pytest.mark.models
def test_real_product_codes(real_hub):
    """Synthetic golden products; an unrelated product must be left to a person."""
    from app.core.config import read_yaml
    from app.core.settings import BACKEND_ROOT
    from app.intake.m04_scoping.product_classifier import full_titles, rank_codes

    titles = full_titles(read_yaml(BACKEND_ROOT / "config" / "scope" / "codes.yaml"))
    golden = {
        "ball bearings": "2814",
        "tapered roller bearings": "2814",
        "steel bars": "2410",
        "electric motors": "2710",
        "nuts and bolts": "2593",
        "software consulting": None,
        "flight software": None,
        "satellite ground control software": None,
    }
    for product, code in golden.items():
        best, score = rank_codes(real_hub, product, titles)[0]
        assert (best if score >= 0.55 else None) == code, (product, best, score)
        assert code or score < 0.35, (product, best, score)
