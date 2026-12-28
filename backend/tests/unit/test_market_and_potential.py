"""Engines of the full build on small synthetic panels and facts."""

import numpy as np
import pytest

from app.analysis.m16_frontier.productivity_engine import pair_change
from app.analysis.m17_benchmark.financial_health_engine import margin_volatility
from app.analysis.m17_benchmark.unit_economics_engine import break_even, contribution
from app.analysis.m18_technology.emergence_tracker import fit_curve, growth, logistic, stage
from app.analysis.m18_technology.portfolio_proximity_engine import class_cosine, text_distance
from app.analysis.m18_technology.technology_efficiency_linker import rank_correlation
from app.analysis.m19_market_position.exposure_engine import dependence, price_shock
from app.analysis.m19_market_position.share_and_concentration_engine import concentration, share_range, share_trend
from app.analysis.m19_market_position.strategic_group_engine import clusters
from app.analysis.m20_potential.headroom_estimator import capacity_limit, market_limit
from app.analysis.m20_potential.product_mix_optimiser import optimise, product_returns
from app.contracts import AnalysisResult, Fact, Figure, PanelSnapshot, Peer, RawDocument, RunState, Taxonomy
from app.core.clock import utc_now
from app.core.runner import Job, Runner
from app.repository.vault import save_raw
from tests.conftest import make_profile
from tests.fixtures.synthetic import industry

INPUTS = ["materials_cost", "employee_cost", "net_fixed_assets", "power_fuel"]
YEARS = ("FY2023", "FY2024", "FY2025")
MINE = {"company_id": "co1", "run_id": "r1", "synthetic": True}
MIX = "product,fiscal_year,sales,contribution,max_share\n"


@pytest.fixture
def desk(services):
    services.store.save_run(RunState(id="r1", run_id="r1", company_id="co1", synthetic=True, offline=True))
    return services


async def go(services, agent):
    done = await Runner(services).execute(Job(agent, 9), services.store.run("r1"))
    found = services.store.find(AnalysisResult, run_id="r1", synthetic=True)
    mine = [r for r in found if r.agent_id == agent]
    return done, mine[-1] if mine else None


def add_panel(services, years=YEARS, firms=16):
    rows = []
    for row in industry(firms, years=years):
        row = {k: float(v) if not isinstance(v, str) else v for k, v in row.items()}
        firm = str(row.pop("firm")).lower().replace(" ", "-")
        rows.append({"firm_id": firm, **{k: row.pop(k) for k in ("fiscal_year", "net_sales", *INPUTS)}, "other": row})
    panel = PanelSnapshot(snapshot_id="s1", inputs=INPUTS, outputs=["net_sales"], rows=rows, unit="INR crore", **MINE)
    services.store.add([panel])
    return rows


def years_of_figures(years=YEARS, step=1.1, **attributes):
    values = {"net_sales": 100, "materials_cost": 55, "employee_cost": 12, "net_fixed_assets": 30, "power_fuel": 4}
    figures = [
        Figure(field_id=k, value=str(round(v * step**t, 2)), unit="INR crore", currency="INR", period=y)
        for t, y in enumerate(years)
        for k, v in values.items()
    ]
    return make_profile(figures=figures, attributes=attributes)


def fact(topic, subject="x", firm=None, **values):
    more = {k: values.pop(k) for k in ("dated", "tier", "statement") if k in values}
    base = {"firm_id": firm, "subject": subject, "topic": topic, "statement": subject, "quote": subject}
    return Fact(**base | {"source_ref": "synthetic", "tier": 1, "synthetic": True, "values": values} | more)


def market(year, low, high, estimates=3):
    return fact(
        "market_size", place="India", scope="ball bearings", year=year, low=low, high=high, unit="INR crore",
        estimates=estimates,
    )  # fmt: skip


async def test_productivity(desk):
    add_panel(desk)
    desk.store.add([years_of_figures()])
    done, found = await go(desk, "M16.7")
    assert done["status"] == "ok" and [s["from"] for s in found.values["steps"]] == ["FY2023", "FY2024"]
    for step in found.values["steps"]:
        for row in step["firms"].values():
            assert row["index"] == pytest.approx(row["catch_up"] * row["frontier_shift"])
        assert step["company"]["index"] == pytest.approx(1, abs=0.25)


def test_productivity_of_a_firm_that_doubles_its_output():
    rng = np.random.default_rng(3)
    early = {f"f{i}": (rng.uniform(1, 2, 2), np.array([1.0])) for i in range(6)}
    late = {k: (x, 2 * y) for k, (x, y) in early.items()}
    rows = pair_change(early, late, ({}, {}))
    assert all(r["frontier_shift"] == pytest.approx(2) and r["catch_up"] == pytest.approx(1) for r in rows.values())


async def test_financial_health(desk):
    rows = add_panel(desk)
    desk.store.add([years_of_figures()])
    done, found = await go(desk, "M17.4")
    first = next(r for r in rows if r["firm_id"] == "synthetic-firm-01" and r["fiscal_year"] == "FY2025")["other"]
    got = found.values["peers"]["synthetic-firm-01"]
    assert done["status"] == "ok" and got["debt_to_equity"] == pytest.approx(first["borrowings"] / first["equity"])
    assert got["margin_volatility"] is not None and "debt_to_equity" in found.values["skipped"]
    table = desk.config.load("ratios")
    assert margin_volatility({"FY2024": {"net_sales": 1}}, table) is None


async def test_unit_economics(desk):
    attributes = {"average_price": 100.0, "variable_cost_per_unit": 60.0, "units_sold": 5000.0}
    fixed = Figure(field_id="fixed_cost", value="100000", unit="INR", currency="INR", period="FY2025")
    desk.store.add([make_profile(attributes=attributes, figures=[fixed])])
    _, found = await go(desk, "M17.5")
    assert found.values["break_even_units"] == pytest.approx(2500) and found.values["safety_margin"] == 0.5
    assert found.values["profit"] == pytest.approx(100_000)
    most = max(found.values["sensitivity"], key=lambda k: found.values["sensitivity"][k]["share"])
    assert most == "average_price"
    assert contribution(100, 60) == {"per_unit": 40, "share": 0.4} and break_even(50, 60, 1) is None


async def test_portfolio_proximity(desk):
    names = {"a": {"F16C": 1.0}, "b": {"F16C": 0.8, "B24B": 0.2}, "c": {"H01L": 1.0}}
    for firm, shares in names.items():
        title = "roller bearing cage" if firm != "c" else "semiconductor wafer etching"
        desk.store.add(
            [
                Peer(firm_id=firm, name=firm, decision="include", **MINE),
                fact("patent_profile", firm, firm, shares=shares, families=12),
                fact("patent", f"p{firm}", firm, statement=title),
            ]
        )
    done, found = await go(desk, "M18.3")
    assert done["status"] == "ok" and found.values["nearest"]["a"][0]["firm"] == "b"
    assert found.values["cosine"]["a / c"] == 0 and not found.warnings
    assert found.values["text_distance"]["a / b"] < found.values["text_distance"]["a / c"]
    assert class_cosine({"a": {"x": 1}, "b": {"x": 3}})[0, 1] == pytest.approx(1)
    same = np.eye(3)
    assert text_distance(same, same) == pytest.approx(0, abs=1e-9)


async def test_emergence(desk):
    last = utc_now().year - 1
    years = list(range(last - 14, last + 1))
    counts = {str(y): int(logistic(np.array(i), 200, 0.9, 6)) for i, y in enumerate(years)}
    desk.store.add([fact("papers", "sensor bearing", counts=counts), Taxonomy(capabilities=[], label="x", **MINE)])
    _, found = await go(desk, "M18.4")
    row = found.values["series"]["papers: sensor bearing"]
    assert row["stage"] == "mature" and row["fit"]["ceiling"] == pytest.approx(200, rel=0.05)
    table = desk.config.get("analysis", "stages")
    assert stage(fit_curve(years, [1.0, 9, 2, 8, 1, 7, 2, 9, 1, 8, 2, 7, 1, 9, 3]), table) == "unclear"
    assert growth([2020, 2021], [0, 5])["yearly_growth"] is None


async def test_technology_and_scores_are_only_associated(desk):
    peers = {f"f{i} FY2025": {"dea": 0.5 + 0.05 * i} for i in range(8)}
    firms = {f"f{i}": {"low": 0.1 * i, "high": 0.1 * i + 0.1, "coverage": 0.8} for i in range(8)}
    base = {"module": "M16", "agent_id": "x", **MINE}
    scores = {"peers": peers, "company": {"actual": {"theta": 0.7}}, "main": "actual"}
    firms["company"] = {"low": 0.2, "high": 0.5, "coverage": 0.4}
    desk.store.add([AnalysisResult(topic="envelopment", values=scores, **base)])
    done, _ = await go(desk, "M18.5")
    assert done["problems"][0]["code"] == "missing_input"
    desk.store.add([AnalysisResult(topic="maturity", values={"firms": firms}, **base)])
    done = await Runner(desk).execute(Job("M18.5", 10), desk.store.run("r1"))
    found = desk.store.get(done["records"][0][1])
    assert found.values["correlation"]["rho"] == pytest.approx(1) and "association only" in found.warnings[0]
    rule = desk.config.get("analysis", "technology_link")
    assert rank_correlation(found.values["points"][:3], rule, 7) is None


async def test_market_share(desk):
    add_panel(desk)
    weak = market(2025, 100, 100, estimates=1).model_copy(update={"tier": 3})
    desk.store.add([years_of_figures(), weak])
    done, found = await go(desk, "M19.1")
    assert found is None and "no share figure" in done["problems"][0]["message"]
    desk.store.add([market(2024, 9000, 11000), market(2025, 10000, 12000)])
    done = await Runner(desk).execute(Job("M19.1", 10), desk.store.run("r1"))
    found = desk.store.get(done["records"][0][1])
    own = found.values["company"]
    assert own["low"] == pytest.approx(121 / 12000) and own["high"] == pytest.approx(121 / 10000)
    assert found.values["hhi"][0] < found.values["hhi"][1] <= 1e4
    assert any("export share is unknown" in w for w in found.warnings)


def test_share_arithmetic():
    assert share_range((10, 20), (100, 200)) == (0.05, 0.2)
    assert concentration([(0.5, 0.5), (0.5, 0.5)])[0] == pytest.approx(5000)
    assert share_trend({2024: (0.1, 0.2), 2025: (0.15, 0.3)}) == "no clear change"
    assert share_trend({2024: (0.1, 0.12), 2025: (0.15, 0.3)}) == "rising"


async def test_strategic_groups(desk):
    rng = np.random.default_rng(1)
    rows = np.vstack([rng.normal(-2, 0.2, (10, 3)), rng.normal(2, 0.2, (10, 3))])
    found = clusters(rows, desk.config.get("analysis", "market", "groups"), 7)
    assert len(found["means"]) == 2 and len(set(found["labels"][:10])) == 1 and found["stability"] > 0.9
    add_panel(desk)
    desk.store.add([years_of_figures()])
    done, result = await go(desk, "M19.2")
    assert done["status"] == "ok" and sum(len(g["firms"]) for g in result.values["groups"]) == 16
    assert result.values["company"]["distance"] >= 0


async def test_growth_split_adds_up(desk):
    add_panel(desk)
    prices = fact("price_index", values={"2022": 100, "2023": 104, "2024": 108, "2025": 112})
    code = desk.config.get("analysis", "series", "price_index")
    prices = prices.model_copy(update={"values": {"code": code, "values": prices.values["values"]}})
    desk.store.add([years_of_figures(), prices])
    _, found = await go(desk, "M19.3")
    v = found.values
    assert v["growth"] == pytest.approx(np.log(1.21), abs=1e-3) and v["basis"] == "peer panel"
    assert v["market"] + v["price"] + v["share"] == pytest.approx(v["growth"])


async def test_growth_needs_two_years(desk):
    add_panel(desk)
    desk.store.add([years_of_figures(YEARS[2:])])
    done, found = await go(desk, "M19.3")
    assert found is None and done["problems"][0]["code"] == "missing_input"


async def test_exposure(desk):
    add_panel(desk)
    desk.store.add([years_of_figures(top_supplier_share=60.0, imported_share=30.0)])
    _, found = await go(desk, "M19.4")
    v = found.values
    assert v["largest_supplier"]["level"] == "high" and v["imported"]["level"] == "medium"
    assert v["largest_customer"]["level"] == "unknown" and v["price_shock"]["low"] < 0 < v["price_shock"]["high"]
    assert dependence(10, {"medium": 25, "high": 50}) == "low"
    calm = price_shock(0.5, 0.0, (1e-9, 1e-9), (0.5, 0.5), 100, 7)
    assert calm["low"] == pytest.approx(0, abs=1e-5)


def scenario_result(sales=80.0, ceiling=100.0):
    row = {"sales": sales, "ceiling": ceiling, "state": "within", "room": ceiling - sales}
    values = {
        "main": "actual",
        "scenarios": {"actual": row},
        "unit": "INR crore",
        "ranges": {"theta": None, "above_best_practice": []},
    }
    return AnalysisResult(module="M16", agent_id="M16.5", topic="scenarios", values=values, **MINE)


async def test_headroom_is_the_tightest_limit(desk):
    desk.store.add([scenario_result(), make_profile(attributes={"utilisation": 88.0})])
    _, found = await go(desk, "M20.3")
    assert found.values["limit"] == "capacity" and found.values["value"] == pytest.approx(80 / 0.88)
    assert found.values["limits"]["market"] is None and "market" in found.warnings[0]
    assert capacity_limit(80, None) is None and capacity_limit(80, 0) is None
    assert market_limit({"total": {"high": 1000}, "peers": {"a": [0.1, 0.2]}}) == 200


async def test_risks_follow_the_rule_table(desk):
    exposure = {"largest_supplier": {"level": "high"}, "price_shock": {"low": -1.0}}
    desk.store.add(
        [
            scenario_result(),
            AnalysisResult(module="M19", agent_id="M19.4", topic="exposure", values=exposure, **MINE),
        ]
    )
    _, found = await go(desk, "M20.4")
    ids = [r["id"] for r in found.values["risks"]]
    assert ids == ["supplier", "no_market_total"]
    assert not any(c.isdigit() for r in found.values["risks"] for c in r["text"])


def mix_file(years=6):
    rng = np.random.default_rng(2)
    rows = [
        f"{p},FY{2020 + t},{s},{round(s * (m + rng.normal(0, d)), 3)},{cap}"
        for p, s, m, d, cap in (("Ball", 60, 0.2, 0.01, 90), ("Taper", 30, 0.3, 0.08, 50), ("Hub", 10, 0.25, 0.03, 40))
        for t in range(years)
    ]
    return (MIX + "\n".join(rows)).encode()


async def add_mix(services, data):
    sha = save_raw(services.settings, data)
    services.store.add(
        [
            RawDocument(
                origin="upload", fetched_at=utc_now(), sha256=sha, size=len(data), mime="text/csv",
                doc_type="product_lines", licence="user", title="mix", tier=1, company_id="co1", synthetic=True,
            )
        ]
    )  # fmt: skip
    return await Runner(services).execute(Job("M20.5", 9), services.store.run("r1"))


async def test_product_mix(desk):
    done = await add_mix(desk, mix_file())
    values = desk.store.get(done["records"][0][1]).values
    risks = [p["risk"] for p in values["frontier"]]
    returns = [p["return"] for p in values["frontier"]]
    assert risks == sorted(risks) and returns == sorted(returns) and len(risks) == 9
    for mix in [p["mix"] for p in values["frontier"]] + [values["cvar"]["mix"]]:
        assert sum(mix) == pytest.approx(1) and all(
            w <= c + 1e-6 for w, c in zip(mix, values["max_share"], strict=True)
        )
    assert values["cvar"]["return"] >= values["current"]["return"] - 1e-6


@pytest.mark.parametrize("data", [b"product,sales\nA,1", MIX.encode() + b"A,FY2024,0,1,50"])
async def test_bad_product_file_is_reported(desk, data):
    done = await add_mix(desk, data)
    assert done["count"] == 0 and done["problems"][0]["code"] == "unreadable"


async def test_short_product_history_is_not_used(desk):
    done = await add_mix(desk, mix_file(years=3))
    assert done["count"] == 0 and done["problems"][0]["code"] == "missing_input"


def test_mix_by_hand():
    table, mix, caps = product_returns(b"product,fiscal_year,sales,contribution\nA,FY1,10,2\nB,FY1,30,9")
    assert list(table.iloc[0]) == [0.2, 0.3] and list(mix) == [0.25, 0.75] and list(caps) == [1, 1]
    rates = np.array([[0.1, 0.2], [0.1, 0.2], [0.1, 0.21], [0.1, 0.19]])
    assert optimise(rates, np.array([0.5, 0.5]), np.array([1.0, 0.6]), 3, 0.8)["frontier"][-1]["mix"][1] <= 0.6 + 1e-6
