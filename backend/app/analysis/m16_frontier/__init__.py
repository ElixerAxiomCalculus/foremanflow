from app.analysis.m16_frontier.adjudicator import Adjudicator
from app.analysis.m16_frontier.envelopment_engine import EnvelopmentEngine
from app.analysis.m16_frontier.model_builder import ModelBuilder
from app.analysis.m16_frontier.noise_aware_engine import NoiseAwareEngine
from app.analysis.m16_frontier.productivity_engine import ProductivityEngine
from app.analysis.m16_frontier.scenario_engine import ScenarioEngine
from app.analysis.m16_frontier.uncertainty_engine import UncertaintyEngine

AGENTS = [
    ModelBuilder,
    EnvelopmentEngine,
    NoiseAwareEngine,
    UncertaintyEngine,
    ScenarioEngine,
    Adjudicator,
    ProductivityEngine,
]
