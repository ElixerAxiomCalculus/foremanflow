from app.assurance.m22_critic.consistency_checker import ConsistencyChecker
from app.assurance.m22_critic.language_checker import LanguageChecker
from app.assurance.m22_critic.number_checker import NumberChecker
from app.assurance.m22_critic.rewrite_loop_controller import RewriteLoopController
from app.assurance.m22_critic.source_checker import SourceChecker

AGENTS = [NumberChecker, SourceChecker, LanguageChecker, ConsistencyChecker, RewriteLoopController]
