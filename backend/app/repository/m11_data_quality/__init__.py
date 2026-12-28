from app.repository.m11_data_quality.conflict_resolver import ConflictResolver
from app.repository.m11_data_quality.coverage_reporter import CoverageReporter
from app.repository.m11_data_quality.identity_checker import IdentityChecker
from app.repository.m11_data_quality.normaliser import Normaliser
from app.repository.m11_data_quality.outlier_detector import OutlierDetector

AGENTS = [Normaliser, IdentityChecker, ConflictResolver, OutlierDetector, CoverageReporter]
