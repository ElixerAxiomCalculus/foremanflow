from app.domain.m13_company.capacity_extractor import CapacityExtractor
from app.domain.m13_company.profile_builder import ProfileBuilder
from app.domain.m13_company.quality_certification_reader import QualityCertificationReader
from app.domain.m13_company.strategy_event_reader import StrategyEventReader

AGENTS = [ProfileBuilder, CapacityExtractor, StrategyEventReader, QualityCertificationReader]
