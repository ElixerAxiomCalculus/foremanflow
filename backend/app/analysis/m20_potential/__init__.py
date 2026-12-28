from app.analysis.m20_potential.gap_valuer import GapValuer
from app.analysis.m20_potential.headroom_estimator import HeadroomEstimator
from app.analysis.m20_potential.lever_mapper import LeverMapper
from app.analysis.m20_potential.product_mix_optimiser import ProductMixOptimiser
from app.analysis.m20_potential.risk_register_builder import RiskRegisterBuilder

AGENTS = [GapValuer, LeverMapper, HeadroomEstimator, RiskRegisterBuilder, ProductMixOptimiser]
