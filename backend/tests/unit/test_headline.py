"""The bias-corrected value leads, the raw value stands beside it, and the largest gap is named."""

import numpy as np
import pytest

from app.analysis.engine.fast import interval
from app.assurance.claim_maker import ClaimMaker
from app.assurance.m21_interpretation.finance_interpreter import gap_claims, position_claims
from app.contracts import AnalysisResult
from app.delivery.m23_visualisation.table_card_builder import metric_card
from app.delivery.m24_report.follow_up_answerer import best_claims, question_router


def result(topic, values, **more):
    return AnalysisResult(module="M", agent_id="M", topic=topic, values=values, synthetic=True, **more)


def maker(services):
    return ClaimMaker(services.config.load("templates/claims"), 1, "INR crore", 0, {})


def line(label, kind, value, raw, low, high):
    return {"line": label, "label": label, "kind": kind, "value": value, "raw": raw, "interval": [low, high]}


LINES = [
    line("power and fuel", "cost", 1.0, 0.6, 0.2, 1.8),
    line("cost of materials consumed", "cost", 4.0, 3.1, 3.3, 4.6),
    line("employee cost", "cost", -0.5, -0.9, -1.0, 0.1),
    line("net fixed assets", "capital", 9.0, 8.0, 8.5, 9.9),
]


def gaps(services, rows):
    make = maker(services)
    gap_claims(make, {"gap_values": result("gap_values", {"gaps": rows})}, 100.0)
    return {c.template_id: c for c in make.claims}


@pytest.mark.parametrize("seed", range(20))
def test_corrected_score_lies_inside_its_range(seed):
    rng = np.random.default_rng(seed)
    draws = np.r_[rng.normal(0.9, 0.02, 200), rng.uniform(1, 40, seed % 5)]
    corrected, low, high = interval(draws, 0.85)
    assert low <= corrected <= high


def test_score_claim_leads_with_the_corrected_value(services):
    env = result("envelopment", {"main": "actual", "company": {"actual": {"theta": 0.87}}, "negative": False})
    unc = result("uncertainty", {"company": {"corrected": 0.83}}, intervals={"company": (0.80, 0.86)})
    make = maker(services)
    position_claims(make, {"envelopment": env, "uncertainty": unc})
    text = make.claims[0].rendered()
    assert text.startswith(
        "The bias-corrected cost score is 0.83, in a range of 0.80 to 0.86, and the raw score is 0.87"
    )


@pytest.mark.parametrize(("theta", "words"), [(1.0, "no observed peer mix"), (1.1, "claim more than")])
def test_firm_at_the_line_also_shows_both_values(services, theta, words):
    env = result("envelopment", {"main": "actual", "company": {"actual": {"theta": theta}}, "negative": False})
    unc = result("uncertainty", {"company": {"corrected": 0.93}}, intervals={"company": (0.9, 0.99)})
    make = maker(services)
    position_claims(make, {"envelopment": env, "uncertainty": unc})
    text = make.claims[0].rendered()
    assert words in text and "bias-corrected cost score is 0.93" in text and f"raw score is {theta:.2f}" in text


def test_largest_gap_is_the_largest_cost_above_the_peers(services):
    found = gaps(services, LINES)
    text = found["largest_sure"].rendered()
    assert "largest unfavourable cost gap" in text and "cost of materials consumed" in text
    assert "₹4.0 crore after bias correction" in text and "raw value is ₹3.1 crore" in text
    assert "employee cost" not in " ".join(c.rendered() for c in found.values())


def test_no_unfavourable_gap_is_said(services):
    better = [{**row, "raw": -1.0} for row in LINES]
    found = gaps(services, better)
    assert list(found) == ["gap_none"] and "No cost line lies above" in found["gap_none"].rendered()


@pytest.mark.parametrize(
    ("question", "direct"),
    [
        ("What is our largest cost gap?", True),
        ("Largest cost gap", True),
        ("Which is the biggest gap against peers?", True),
        ("Where do we overspend most?", True),
        ("What is our largest technology gap?", False),
        ("Which risk is largest?", False),
        ("Why is our power cost high?", False),
    ],
)
def test_question_on_the_largest_gap_is_routed(services, question, direct):
    route = question_router(question, services.config.load("rules/questions"))
    assert ("largest_sure" in route["direct"]) is direct


def test_card_shows_the_raw_value():
    row = metric_card("Cost score", 0.83, "ratio", "", 0.80, 0.86, raw=0.87)[0]
    assert (row["value"], row["low"], row["high"], row["raw"]) == ("0.83", "0.80", "0.86", "0.87")


@pytest.mark.parametrize(
    ("question", "first"),
    [
        ("Are our power costs higher than those of our peers?", "ratio_worse_percent"),
        ("Why is our power cost a problem?", "largest_sure"),
        ("What is the gap in materials cost worth?", None),
    ],
)
def test_a_named_cost_is_answered_with_that_cost(services, question, first):
    gap = gaps(services, [line("power and fuel", "cost", 4.0, 3.0, 3.5, 4.5)])["largest_sure"]
    ratio = gap.model_copy(update={"key": "c90", "template_id": "ratio_worse_percent"})
    table = services.config.load("rules/questions")
    found = best_claims(question, [gap, ratio], question_router(question, table), table)
    assert (found[0].template_id if found else None) == first
