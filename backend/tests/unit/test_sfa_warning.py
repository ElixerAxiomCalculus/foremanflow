"""A voting SFA whose search did not settle is named in the report, and nothing else moves."""

import pytest

from app.analysis.m16_frontier.adjudicator import model_scores
from app.analysis.m16_frontier.noise_aware_engine import UNSETTLED, sfa_note
from app.assurance.claim_maker import ClaimMaker
from app.assurance.m21_interpretation.finance_interpreter import confidence_claims
from app.contracts import AnalysisResult


def fit(converged, votes=True):
    return {"converged": converged, "votes": votes, "wrong_skew": not votes, "peers": {"a": 0.9}}


@pytest.mark.parametrize(
    ("converged", "votes", "notes"), [(False, True, [UNSETTLED]), (True, True, []), (False, False, [])]
)
def test_only_a_voting_unsettled_model_is_named(converged, votes, notes):
    assert sfa_note(fit(converged, votes)) == notes


def test_the_vote_stays():
    voters = [model_scores(None, {"sfa": fit(converged)})[0] for converged in (True, False)]
    assert voters[0] == voters[1] == {"sfa": {"a": 0.9}}


def test_the_warning_is_the_last_statement_and_moves_no_other(services):
    def statements(warnings):
        found = {
            "noise_aware": AnalysisResult(
                module="M16", agent_id="M16.3", topic="noise_aware", values={}, warnings=warnings, synthetic=True
            ),
            "productivity": AnalysisResult(
                module="M16", agent_id="M16.7", topic="productivity", values={}, warnings=["A note."], synthetic=True
            ),
        }
        make = ClaimMaker(services.config.load("templates/claims"), 1, "INR crore", 0, {})
        confidence_claims(make, found, {}, None)
        return [(c.key, c.claim_type, c.rendered()) for c in make.claims]

    without, with_it = statements([]), statements([UNSETTLED])
    assert with_it == [*without, ("c2", "caveat", UNSETTLED)]
