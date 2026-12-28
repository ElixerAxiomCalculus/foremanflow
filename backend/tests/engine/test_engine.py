import numpy as np
import pytest
from datetime import datetime
from scipy.stats import spearmanr

from frontier_engine import (
    analyze,
    dea_all,
    dea_input,
    range_directional,
    sfa_halfnormal,
    simar_wilson,
    stoned,
)
from frontier_engine.schema import Observation, ProvenanceRecord, SourceTier, build_panel
from frontier_engine.synthetic import INPUTS, OUTPUT, make_industry

# Hand-checkable 1-input, 1-output industry.
# A(2,1) B(4,3) C(8,4) are on the VRS frontier; D(6,2) is not.
X4 = np.array([[2.0], [4.0], [8.0], [6.0]])
Y4 = np.array([[1.0], [3.0], [4.0], [2.0]])


def test_crs_equals_productivity_ratio():
    ratio = (Y4 / X4).ravel()
    expected = ratio / ratio.max()
    got = np.array([r.theta for r in dea_all(X4, Y4, "crs")])
    assert np.allclose(got, expected, atol=1e-8)


def test_vrs_hand_solution():
    # D needs y >= 2: halfway between A and B uses x = 3, so theta = 3/6 = 0.5
    r = dea_input(X4[3], Y4[3], X4, Y4, "vrs")
    assert r.theta == pytest.approx(0.5, abs=1e-8)
    assert set(r.peers()) == {0, 1}
    assert r.input_targets[0] == pytest.approx(3.0, abs=1e-8)
    assert [dea_input(X4[j], Y4[j], X4, Y4, "vrs").efficient for j in range(3)] == [True] * 3


def test_targets_land_on_frontier():
    df, _ = make_industry(n=30, seed=1)
    X, Y = df[INPUTS].to_numpy(), df[[OUTPUT]].to_numpy()
    for j in range(5):
        r = dea_input(X[j], Y[j], X, Y, "vrs")
        back = dea_input(r.input_targets, r.output_targets, X, Y, "vrs")
        assert back.theta == pytest.approx(1.0, abs=1e-6)


def test_scenario_super_efficiency():
    # A plan with the output of B at half B's input beats everyone under CRS
    r = dea_input(np.array([2.0]), np.array([3.0]), X4, Y4, "crs")
    assert r.theta > 1


def test_vrs_super_efficiency_can_be_infeasible():
    # Output beyond every observed firm: no convex combination reaches it
    r = dea_input(np.array([5.0]), np.array([10.0]), X4, Y4, "vrs")
    assert r.status == "infeasible"


def test_rdm_handles_negative_profit():
    X = np.array([[10.0], [12.0], [9.0]])
    Y = np.array([[5.0, -1.0], [6.0, 2.0], [5.5, 3.0]])
    effs = [range_directional(X[j], Y[j], X, Y).efficiency for j in range(3)]
    assert effs[2] == pytest.approx(1.0, abs=1e-8)
    assert effs[0] < 1


def test_estimators_recover_true_efficiency_ranking():
    df, true_te = make_industry(n=80, seed=7)
    X, y = df[INPUTS].to_numpy(), df[OUTPUT].to_numpy()
    sfa = sfa_halfnormal(X, y)
    assert sfa.beta[1:].sum() == pytest.approx(0.9, abs=0.15)  # true RTS 0.9
    assert spearmanr(sfa.efficiency, true_te)[0] > 0.8
    st = stoned(X, y)
    assert spearmanr(st.efficiency, true_te)[0] > 0.7
    dea = [r.theta for r in dea_all(X, y.reshape(-1, 1), "vrs")]
    assert spearmanr(dea, true_te)[0] > 0.6


def test_bootstrap_intervals_are_ordered():
    df, _ = make_industry(n=20, seed=3)
    X, Y = df[INPUTS].to_numpy(), df[[OUTPUT]].to_numpy()
    bs = simar_wilson(X, Y, B=60, seed=0)
    assert np.all(bs.ci_low <= bs.ci_high + 1e-9)
    assert np.all(bs.theta_bc <= bs.theta + 1e-9)  # DEA is biased upward


def test_build_panel_drops_incomplete_and_tier3():
    prov = lambda tier, conf=0.9: ProvenanceRecord(
        source_tier=tier,
        source_ref="test",
        extraction_method="manual",
        extracted_at=datetime(2026, 10, 7),
        confidence=conf,
    )
    obs = [
        Observation(
            firm_id="A",
            fiscal_year="FY24",
            variable="x",
            value=1,
            unit="cr",
            provenance=prov(SourceTier.STRUCTURED),
        ),
        Observation(
            firm_id="A",
            fiscal_year="FY24",
            variable="y",
            value=2,
            unit="cr",
            provenance=prov(SourceTier.STRUCTURED),
        ),
        Observation(
            firm_id="B",
            fiscal_year="FY24",
            variable="x",
            value=1,
            unit="cr",
            provenance=prov(SourceTier.STRUCTURED),
        ),
        Observation(
            firm_id="B",
            fiscal_year="FY24",
            variable="y",
            value=2,
            unit="cr",
            provenance=prov(SourceTier.OPEN_WEB),
        ),
    ]
    panel, dropped = build_panel(obs, ["x"], ["y"])
    assert list(panel.index.get_level_values(0)) == ["A"]
    assert dropped.loc[("B", "FY24"), "missing"] == ["y"]


def test_analyze_contract_and_scenario():
    df, _ = make_industry(n=25, seed=11)
    plan = {**df.iloc[0][INPUTS].to_dict(), OUTPUT: float(df.iloc[0][OUTPUT]) * 0.8}
    res = analyze(df, INPUTS, [OUTPUT], target=plan, bootstrap_B=40)
    firm = res["firms"]["FIRM_00"]
    for key in [
        "dea_theta",
        "dea_ci95",
        "peers",
        "input_targets",
        "rdm_efficiency",
        "sfa_efficiency",
        "stoned_efficiency",
    ]:
        assert key in firm
    sc = res["scenario"]
    assert sc["dea_status"] == "optimal"
    assert all(g <= 1e-9 for g in sc["input_gap_pct"].values())  # targets never raise inputs
