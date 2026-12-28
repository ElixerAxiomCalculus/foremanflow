"""Steps 8 and 9 on a labelled synthetic panel, twice with the same seed."""

import pytest

from app.contracts import AnalysisResult, Figure, RunState
from app.core.runner import Job, Runner
from tests.conftest import make_profile
from tests.fixtures.synthetic import company_body, industry, panel_csv, plan_body
from tests.integration.test_finance_extraction import file

ANALYSIS = ("M16.1", "M16.2", "M16.3", "M16.4", "M16.5", "M16.6", "M17.1", "M17.2", "M17.3", "M20.1", "M20.2")


async def analyse(services, run, body, rows=None):
    services.config.load("analysis").update(bootstrap_draws=60, report_bootstrap_draws=60, rts_draws=4, error_draws=8)
    state = RunState(id=run, run_id=run, company_id=run, synthetic=True, offline=True)
    services.store.save_run(state)
    figures = [Figure(**f) for f in body["figures"]]
    services.store.add([make_profile(run, figures=figures)])
    document = file(services, panel_csv(rows or industry(12)), mime="text/csv", kind="panel_template")
    summaries = {}
    await Runner(services).execute(Job("M07.4", 0, params={"document_id": document.id}), state)
    for agent in ("M04.4", "M11.1", "M09.5", *ANALYSIS):
        summaries[agent] = await Runner(services).execute(Job(agent, 9), state)
        assert summaries[agent]["status"] in ("ok", "partial"), summaries[agent]
    found = services.store.find(AnalysisResult, company_id=run, run_id=run, synthetic=True)
    return {r.topic: r for r in found}, summaries


async def test_operating_company(make_services):
    services = make_services()
    got, _ = await analyse(services, "r1", company_body())
    assert {"scenarios", "leading_group", "ratios", "percentiles", "cost_bridge", "gap_values", "levers"} <= set(got)
    theta = got["envelopment"].values["company"]["actual"]["theta"]
    assert got["scenarios"].values["scenarios"]["actual"]["theta"] == pytest.approx(theta)
    bridge = got["cost_bridge"].values
    assert sum(r["gap"] for r in bridge["lines"]) == pytest.approx(bridge["total"], abs=1e-12)
    targets = got["envelopment"].values["company"]["actual"]
    for gap in got["gap_values"].values["gaps"]:
        assert gap["raw"] == pytest.approx(gap["figure"] - targets["input_targets"][gap["line"]])
        assert gap["interval"][0] <= gap["value"] <= gap["interval"][1]
    ballot = got["leading_group"].values
    assert ballot["leading"] and set(ballot["leading_firms"]) <= {n.rsplit(" ", 1)[0] for n in ballot["votes"]}
    assert all(ballot["votes"][n] >= ballot["needed"] for n in ballot["leading"])
    levers = got["levers"].values["levers"]
    assert levers and all(v.get("value", 1) > 0 for v in levers)
    assert got["percentiles"].values["ratios"]["materials_share"]["median"] > 0
    again, _ = await analyse(services, "r2", company_body())
    for topic, result in got.items():
        assert again[topic].values == result.values and again[topic].intervals == result.intervals, topic


async def test_plan_is_scored_as_a_range(make_services):
    got, summaries = await analyse(make_services(), "r1", plan_body())
    ranges = got["scenarios"].values["ranges"]
    assert ranges["scenarios"] == ["low", "expected", "high"] and got["scenarios"].values["main"] == "expected"
    assert got["scenarios"].values["plan"] is True
    company = got["leading_group"].values["company"]
    assert "sfa" not in company["voters"] and company["leading"] is False
    assert summaries["M16.6"]["status"] == "ok"


async def test_short_panel_is_reported(make_services):
    got, _ = await analyse(make_services(), "r1", company_body(), industry(3))
    assert any("R7" in w for w in got["leading_group"].warnings)
    assert any("names no leading group" in w for w in got["leading_group"].warnings)
