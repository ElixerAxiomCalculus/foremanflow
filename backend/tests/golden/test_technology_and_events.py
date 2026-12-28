"""Golden synthetic sentences through the real small models."""

from pathlib import Path

import pytest

from app.core.config import read_yaml
from app.core.settings import BACKEND_ROOT
from app.domain.m14_technology.process_technology_agent import level_of, term_in
from app.nlp.events import classify
from app.nlp.thresholds import band

GOLDEN = read_yaml(Path(__file__).with_suffix("").parent / "technology_and_events.yaml")
CONFIG = BACKEND_ROOT / "config"


@pytest.mark.models
def test_levels(real_hub):
    rules, cut = (
        read_yaml(CONFIG / "rules" / "technology.yaml"),
        band(read_yaml(CONFIG / "thresholds.yaml"), "capability"),
    )
    listed = {c["name"]: c for c in read_yaml(CONFIG / "taxonomy" / "bearings.yaml")["capabilities"]}
    got = [
        (text, want, level_of(real_hub, text, term_in(text, listed[name]) or name, rules, cut))
        for name, text, want in GOLDEN["levels"]
    ]
    wrong = [g for g in got if (g[2][0] if g[2] else None) != g[1]]
    assert not wrong


@pytest.mark.models
def test_event_classes(real_hub):
    table, cut = read_yaml(CONFIG / "rules" / "events.yaml"), band(read_yaml(CONFIG / "thresholds.yaml"), "event_class")
    texts = [t for t, _ in GOLDEN["events"]]
    found = classify(real_hub, texts, table["classes"], list(table["classes"]), cut)
    wrong = [
        (t, want, found.get(i)) for i, (t, want) in enumerate(GOLDEN["events"]) if found.get(i, (None,))[0] != want
    ]
    assert not wrong
