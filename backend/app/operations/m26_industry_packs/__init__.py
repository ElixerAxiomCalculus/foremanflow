from app.operations.m26_industry_packs.correction_learner import CorrectionLearner
from app.operations.m26_industry_packs.pack_builder import PackBuilder
from app.operations.m26_industry_packs.pack_versioner import PackVersioner

AGENTS = [PackBuilder, CorrectionLearner, PackVersioner]
