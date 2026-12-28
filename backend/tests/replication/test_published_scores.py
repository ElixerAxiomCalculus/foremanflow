"""Figures that papers and independent programs print next to their data."""

import pandas as pd
import pytest

from app.analysis.engine import sfa_halfnormal
from app.core.config import read_yaml
from scripts.replicate import DATA, check_estimator, replicate

# The tables belong to their authors, so the public copy names only their sources.
pytestmark = pytest.mark.skipif(not (DATA / "banks_2016.csv").exists(), reason="the published tables are not here")


@pytest.mark.parametrize(("name", "rounding"), [("banks_2016", 6e-4), ("metafrontier_23", 1e-5)])
def test_published_scores_are_reproduced(name, rounding):
    got = replicate(name)
    assert got["largest_difference"] <= rounding
    assert got["rank_correlation"] >= got["bar"]


@pytest.mark.parametrize(("name", "bar"), [("frontier41", 1e-3), ("pystoned_89", 1e-4)])
def test_noise_aware_models_match_independent_programs(name, bar):
    assert check_estimator(name)["largest_difference"] <= bar


def test_sfa_parameters_match_frontier_41():
    study, table = read_yaml(DATA / "estimators.yaml")["frontier41"], pd.read_csv(DATA / "frontier41.csv")
    got = sfa_halfnormal(table[["x1_capital", "x2_labour"]], table["y1"])
    assert got.beta == pytest.approx(study["coefficients"], abs=1e-3)
    total = got.sigma_u**2 + got.sigma_v**2
    assert total == pytest.approx(study["sigma_squared"], abs=1e-3)
    assert got.sigma_u**2 / total == pytest.approx(study["gamma"], abs=1e-3)
    assert got.loglik == pytest.approx(study["log_likelihood"], abs=1e-4)
