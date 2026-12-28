"""Golden synthetic sentences for the source checker through the real entailment model."""

from pathlib import Path

import pytest

from app.assurance.m22_critic.source_checker import says_it
from app.core.config import read_yaml
from app.core.settings import BACKEND_ROOT
from app.nlp.thresholds import band

GOLDEN = read_yaml(Path(__file__).parent / "claim_support.yaml")
CONFIG = BACKEND_ROOT / "config"


@pytest.mark.models
def test_quotes_support_claims(real_hub):
    cut = band(read_yaml(CONFIG / "thresholds.yaml"), "claim_support")
    texts = read_yaml(CONFIG / "templates" / "claims.yaml")["templates"]["capability_evidence"]["support"]
    wrong = [
        (name, quote, real_hub.entail(quote, [t.format(capability=name) for t in texts]))
        for name, quote, want in GOLDEN["support"]
        if says_it(real_hub, quote, [t.format(capability=name) for t in texts], cut) != want
    ]
    assert not wrong


@pytest.mark.models
def test_wording_follows_from_the_claim(real_hub):
    cut = band(read_yaml(CONFIG / "thresholds.yaml"), "claim_support")
    scores = real_hub.entail_pairs([(a, b) for a, b, _ in GOLDEN["wording"]])
    got = [(b, want, round(s, 3)) for (_, b, want), s in zip(GOLDEN["wording"], scores, strict=True)]
    accepted = [want for _, want, s in got if cut.decide(s) == "accept"]
    # The checker is set for precision: a refused true sentence only brings the template back.
    assert all(accepted) and len(accepted) >= 2, got
