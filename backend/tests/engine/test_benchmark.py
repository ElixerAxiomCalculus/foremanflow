"""Exact sums, limits and known answers of the benchmark maths."""

import re

import numpy as np
import pytest
from hypothesis import given
from hypothesis import settings as limits
from hypothesis import strategies as st

from app.analysis.engine.fast import phi, theta
from app.analysis.leading import vote
from app.analysis.m16_frontier.adjudicator import agreement, disagreements, model_scores, sample_warning
from app.analysis.m16_frontier.scenario_engine import crossing, plan_ranges, score_plan
from app.analysis.m17_benchmark.cost_bridge_builder import bridge
from app.analysis.m17_benchmark.percentile_ranker import band_percentile, peer_percentile, trend
from app.analysis.m17_benchmark.ratio_engine import all_ratios
from app.analysis.m20_potential.gap_valuer import ranking, value_interval
from app.analysis.m20_potential.lever_mapper import cost_levers, scale_levers, technology_levers
from app.analysis.ratios import size_band, weighted_median, weighted_percentile
from app.analysis.shapes import shaped_industry
from app.core.config import read_yaml
from app.core.settings import BACKEND_ROOT

NAMES = ["materials_cost", "employee_cost", "net_fixed_assets", "power_fuel"]
CONFIG = BACKEND_ROOT / "config"


@limits(max_examples=60, deadline=None)
@given(seed=st.integers(0, 10_000), use=st.floats(0.9, 1.8), share=st.floats(0.2, 0.9))
def test_bridge_adds_up_exactly(seed, use, share):
    X, y, _ = shaped_industry("ces", 15, seed=seed)
    x0, y0 = np.median(X, axis=0) * use, np.array([np.quantile(y, share)])
    b = bridge(x0, y0, X, y[:, None], NAMES, ["net_fixed_assets"])
    assert b is not None
    assert sum(r["gap"] for r in b["lines"]) == pytest.approx(b["total"], abs=1e-12)
    assert b["running_cost_gap"] + b["capital_gap"] == pytest.approx(b["total"], abs=1e-12)
    for r in b["lines"]:
        assert r["from_use"] + r["from_output"] == pytest.approx(r["gap"], abs=1e-12)
        assert r["company"] - r["peer"] == pytest.approx(r["gap"], abs=1e-12)


def test_bridge_by_hand():
    X, Y = np.array([[50.0, 10.0], [100.0, 30.0]]), np.array([[100.0], [200.0]])
    b = bridge(np.array([80.0, 20.0]), np.array([100.0]), X, Y, ["m", "e"], [])
    assert b["total"] == pytest.approx(1.0 - 0.6) and b["composite_sales"] == pytest.approx(100)
    assert [r["gap"] for r in b["lines"]] == pytest.approx([0.3, 0.1])


@limits(max_examples=30, deadline=None)
@given(seed=st.integers(0, 10_000), use=st.floats(0.8, 1.5))
def test_two_ways_to_the_sales_ceiling_agree(seed, use):
    """Root finding on the input side meets the output-side programme."""
    X, y, _ = shaped_industry("cobb_douglas", 20, seed=seed)
    Y, x0 = y[:, None], np.median(X, axis=0) * use
    ceiling = phi(x0, np.array([50.0]), X, Y) * 50
    level = crossing(x0, X, Y)
    assert np.isfinite(ceiling) == (level is not None)
    if level is not None:
        assert level == pytest.approx(ceiling, rel=1e-6)
        if level < y.max() * 0.999:
            assert theta(x0, np.array([level * 1.001]), X, Y) > 1 - 1e-9


def test_plan_states():
    X, y, _ = shaped_industry("cobb_douglas", 20, seed=3)
    Y, x0 = y[:, None], np.median(X, axis=0)
    top = crossing(x0, X, Y)
    rows = {
        k: score_plan(x0, np.array([s]), X, Y)
        for k, s in (("low", top / 2), ("expected", top * 1.02), ("high", y.max() * 2))
    }
    assert [r["state"] for r in rows.values()] == ["within", "above best practice", "outside the peer range"]
    got = plan_ranges(rows)
    assert got["above_best_practice"] == ["expected", "high"] and got["theta"][0] <= 1 < got["theta"][1]
    assert rows["low"]["room"] == pytest.approx(top / 2, rel=1e-6)


def test_vote_rule():
    a = {str(i): float(i) for i in range(8)}
    b = {k: -v for k, v in a.items()}
    got = vote({"dea": a, "rdm": a, "sfa": a, "stoned": b}, 0.75, 3)
    assert got["leading"] == ["6", "7"] and got["needed"] == 3
    assert vote({"dea": a, "rdm": a, "sfa": b}, 0.75, 3)["leading"] == []
    assert vote({"dea": a, "rdm": a}, 0.75, 3)["leading"] == []
    ties = {"x": 1.0, "y": 0.9999999999, "z": 0.5, "w": 0.4}
    assert vote({"dea": ties, "rdm": ties, "sfa": ties}, 0.75, 3)["leading"] == ["x", "y"]


def test_wrong_skew_does_not_vote():
    noise = {
        "sfa": {"votes": False, "wrong_skew": True, "peers": {"a": 1.0}},
        "stoned": {"votes": True, "wrong_skew": False, "peers": {"a": 0.9}},
    }
    voters, silent = model_scores({"peers": {"a": {"dea": None, "rdm": 0.8}}}, noise)
    assert sorted(voters) == ["rdm", "stoned"] and "wrong skew" in silent["sfa"] and "dea" in silent
    assert disagreements({"a": 1, "b": 2}, 2) == ["a"]
    assert agreement({"p": {"a": 1, "b": 2, "c": 3}, "q": {"a": 1, "b": 2, "c": 3}}) == {"p/q": pytest.approx(1)}
    assert sample_warning({"enough": True}) is None and "R7" in sample_warning(
        {"enough": False, "firm_years": 9, "needed": 15}
    )


def test_ratios_skip_missing_figures():
    table = read_yaml(CONFIG / "ratios.yaml")
    got = all_ratios({"net_sales": 200.0, "materials_cost": 100.0, "inventories": 20.0, "equity": 50.0}, table)
    assert got["materials_share"] == 50 and got["inventory_days"] == pytest.approx(36.5)
    assert got["employee_share"] is None and got["return_on_capital"] is None and got["payable_days"] is None
    assert all_ratios({"net_sales": 0.0, "materials_cost": 1.0}, table)["materials_share"] is None


def test_percentiles():
    v, w = np.array([1.0, 2.0, 3.0, 4.0]), np.ones(4)
    assert weighted_percentile(2.5, v, w) == 50 and weighted_percentile(2.0, v, w) == 37.5
    assert weighted_median(v, w) == 2.5
    peers = {"a 1": 1.0, "a 2": 1.0, "b 1": 3.0, "c 1": 5.0, "d 1": None}
    weights = {"a 1": 0.5, "a 2": 0.5, "b 1": 1.0, "c 1": 1.0, "d 1": 1.0}
    assert peer_percentile(2.0, peers, weights)["percentile"] == pytest.approx(100 / 3)
    firms = {k: k[0] for k in peers}
    assert band_percentile(2.0, peers, weights, dict.fromkeys(peers, "small"), firms, "small", 4) is None
    assert size_band(1, np.arange(10.0), {"small": 0.33, "mid_tier": 0.75}) == "small"
    line = trend({"FY1": 1.0, "FY2": 2.0, "FY3": 3.0}, 3)
    assert line["slope"] == pytest.approx(1) and trend({"FY1": 1.0, "FY2": None, "FY3": 3.0}, 3) is None


def test_values_and_levers():
    low, high = value_interval(100.0, 5.0, (0.7, 0.9))
    assert (low, high) == pytest.approx((15, 35))
    rows = [
        {
            "line": "net_fixed_assets",
            "label": "net fixed assets",
            "kind": "capital",
            "value": 50.0,
            "raw": 45.0,
            "interval": (10, 60),
        },
        {
            "line": "materials_cost",
            "label": "materials",
            "kind": "cost",
            "value": 20.0,
            "raw": 15.0,
            "interval": (-1, 30),
        },
        {
            "line": "employee_cost",
            "label": "employee cost",
            "kind": "cost",
            "value": 0.1,
            "raw": 0.0,
            "interval": (0, 0),
        },
    ]
    assert [r["line"] for r in ranking(rows)] == ["materials_cost", "employee_cost", "net_fixed_assets"]
    table = read_yaml(CONFIG / "rules" / "levers.yaml")
    levers = cost_levers(rows, table)
    assert "employee_cost" not in {v["gap"] for v in levers}
    assert {v["gap"]: v["certainty"] for v in levers} == {"net_fixed_assets": "high", "materials_cost": "medium"}
    # One row for each gap, and words of bearings only for bearings.
    assert len(levers) == 2 and not re.search("bearing|steel|grinding|machine", str(levers))
    assert "steel" in str(cost_levers(rows, table, "bearings"))
    gaps = [{"capability": "heat_treatment", "state": "unknown for the company", "company": None, "leader": 3}]
    assert technology_levers(gaps, table) == []
    assert scale_levers({"scale": 0.8, "size": "too_small"}, table)[0]["loss"] == pytest.approx(0.2)
    assert scale_levers({"scale": 0.99, "size": "too_small"}, table) == []
