"""Rule R5 where the true efficiency is known: 8 industries of 40 firms per shape."""

import pytest

from app.analysis.rule_test import one_industry, summary
from app.analysis.shapes import SHAPES


def measure(shape):
    return summary([one_industry(shape, seed, 0.75, 3) for seed in range(200, 208)])


def test_earlier_result_is_reproduced():
    """The report's table always asked for three votes."""
    got = measure("cobb_douglas")
    assert got["true"] == 96 and got["raw"] == 116
    assert (got["precision"], got["recall"]) == pytest.approx((0.71, 0.61), abs=0.03)
    assert (got["raw_precision"], got["raw_recall"]) == pytest.approx((0.57, 0.69), abs=0.01)
    assert got["precision"] > got["raw_precision"]


@pytest.mark.parametrize("shape", [s for s in SHAPES if s != "cobb_douglas"])
def test_a_silent_model_does_not_lower_the_bar(shape):
    """SFA or StoNED cannot vote in these two industries, so the earlier rule asked for only two votes."""
    got = summary([one_industry(shape, seed, 0.75, 3) for seed in (1024, 1027)])
    assert got["sfa_abstained"] + got["stoned_abstained"] > 0
    assert got["flagged"] < got["majority"]


@pytest.mark.parametrize("shape", [s for s in SHAPES if s != "cobb_douglas"])
def test_rule_beats_raw_dea_on_other_shapes(shape):
    got = measure(shape)
    assert got["precision"] > got["raw_precision"], got
