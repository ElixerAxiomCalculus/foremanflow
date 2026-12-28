from app.analysis.m17_benchmark.cost_bridge_builder import CostBridgeBuilder
from app.analysis.m17_benchmark.financial_health_engine import FinancialHealthEngine
from app.analysis.m17_benchmark.percentile_ranker import PercentileRanker
from app.analysis.m17_benchmark.ratio_engine import RatioEngine
from app.analysis.m17_benchmark.unit_economics_engine import UnitEconomicsEngine

AGENTS = [RatioEngine, PercentileRanker, CostBridgeBuilder, FinancialHealthEngine, UnitEconomicsEngine]
