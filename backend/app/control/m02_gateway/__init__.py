from app.control.m02_gateway.confidentiality_guard import ConfidentialityGuard
from app.control.m02_gateway.injection_shield import InjectionShield
from app.control.m02_gateway.model_router import ModelRouter
from app.control.m02_gateway.prompt_registry import PromptRegistry
from app.control.m02_gateway.source_policy import SourcePolicyChecker

AGENTS = [SourcePolicyChecker, ConfidentialityGuard, ModelRouter, PromptRegistry, InjectionShield]
