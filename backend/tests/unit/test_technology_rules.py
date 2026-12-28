import re

import pytest

from app.analysis.m18_technology.capability_gap_engine import compare_ranges, missing_capabilities
from app.analysis.m18_technology.maturity_scorer import unknown_range
from app.analysis.textrank import key_phrases, phrase_clusters
from app.core.config import read_yaml
from app.core.settings import BACKEND_ROOT
from app.domain.m14_technology.standards_agent import states_compliance, upcoming_change
from app.domain.m14_technology.technology_taxonomy_builder import checked_weights, propose_capabilities
from app.domain.m15_market_news.market_size_agent import collect_estimate, definition
from app.domain.m15_market_news.news_event_agent import Story, linked_firm, merge_duplicates
from app.domain.m15_market_news.source_credibility_rater import publisher_tier, two_sources


def test_report_example_of_equation_nine():
    weights = {"finishing": 0.25, "ceramic": 0.20, "inspection": 0.25, "seals": 0.15, "sensors": 0.15}
    got = unknown_range({"finishing": 2, "inspection": 1, "seals": 2}, weights)
    assert (round(got["low"], 2), round(got["high"], 2)) == (0.26, 0.61) and got["coverage"] == pytest.approx(0.65)
    leader = unknown_range({"finishing": 4, "ceramic": 3, "inspection": 4, "seals": 3, "sensors": 3}, weights)
    assert round(leader["low"], 2) == round(leader["high"], 2) == 0.88
    assert unknown_range({}, weights) == pytest.approx({"low": 0, "high": 1, "coverage": 0})


def test_unknown_is_never_level_zero():
    gaps = missing_capabilities({"a": None, "b": 0, "c": 4}, {"x": {"a": 3, "b": 2, "c": 4}, "y": {"a": None, "b": 1}})
    assert [(g["capability"], g["state"]) for g in gaps] == [("b", "behind"), ("a", "unknown for the company")]
    assert compare_ranges({"low": 0.2, "high": 0.4}, {"low": 0.5, "high": 0.9}) == "behind"
    assert compare_ranges({"low": 0.2, "high": 0.6}, {"low": 0.5, "high": 0.9}) == "not separable"


def test_draft_list_is_labelled_and_adds_up():
    table = read_yaml(BACKEND_ROOT / "config" / "taxonomy" / "bearings.yaml")
    assert checked_weights(table["capabilities"])[1] and not table["approved"] and table["label"] == "unapproved list"


def test_proposals_skip_known_groups():
    known = [{"id": "k", "terms": ["coating"], "cpc": ["C23C"]}]
    clusters = [["coating", "coated ring"], ["cage design", "polymer cage"]]
    got = propose_capabilities([], clusters, known)
    assert [g["terms"] for g in got] == [["cage design", "polymer cage"]]


def test_phrases():
    texts = ["polymer cage for ball bearing"] * 3 + ["vibration sensor for rail axle"] * 3
    assert key_phrases(["polymer cage", "steel cage", "cage with polymer coating"], 1) == ["cage"]
    assert len(phrase_clusters(texts, 2, 3)) == 2 and phrase_clusters(texts[:2], 2, 3) == []


def test_news_helpers():
    firms = {"a": "alpha bearings", "b": "alpha"}
    assert linked_firm("Alpha Bearings Ltd opens plant", firms) == "a" and linked_firm("Alphabet news", firms) is None
    same = "Alpha opens a new plant in the west of the country"
    stories = [
        Story(same, "u1", "p1", None, "d", "a"),
        Story(same, "u2", "p2", None, "d", "a"),
        Story(same, "u3", "p3", None, "d", "b"),
    ]
    merged = merge_duplicates(stories, 0.6)
    assert len(merged) == 2 and merged[0].others == ["p2"]
    assert two_sources(["www.a.example", "a.example"]) is False and two_sources(["a.example", "b.example"])
    table = {"established": ["reuters.com"]}
    assert publisher_tier("www.reuters.com", table) == "established"
    assert publisher_tier("notreuters.com", table) == "other"


def test_market_sentences():
    cues = ["market size"]
    got = collect_estimate("The market size was USD 2.5 billion in 2023.", cues)
    assert (got and got["value"] == 2500000000.0) or got["value"] == 2.5
    assert got["year"] == 2023 and collect_estimate("Sales were USD 2 billion.", cues) is None
    assert definition("The global ball bearings market size", ["India", "global"], "ball bearings") == (
        "global",
        "ball bearings",
    )


def test_standard_sentences():
    assert states_compliance("Parts comply with ISO 15.") and not states_compliance("Parts do not comply with ISO 15.")
    assert upcoming_change("ISO 15 is under revision", ["under revision"])
    pattern = read_yaml(BACKEND_ROOT / "config" / "rules" / "technology.yaml")["standards"]
    assert not re.search(pattern, "This is 2024")
