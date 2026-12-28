from app.operations.m25_observability.drift_monitor import DriftMonitor
from app.operations.m25_observability.golden_set_evaluator import GoldenSetEvaluator
from app.operations.m25_observability.regression_gate import RegressionGate
from app.operations.m25_observability.tracer import Tracer

AGENTS = [Tracer, GoldenSetEvaluator, RegressionGate, DriftMonitor]
