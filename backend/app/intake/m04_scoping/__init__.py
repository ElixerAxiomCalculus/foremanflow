from app.intake.m04_scoping.industry_code_mapper import IndustryCodeMapper
from app.intake.m04_scoping.product_classifier import ProductClassifier
from app.intake.m04_scoping.research_brief_writer import ResearchBriefWriter
from app.intake.m04_scoping.sbu_splitter import SbuSplitter
from app.intake.m04_scoping.variable_set_selector import VariableSetSelector

AGENTS = [ProductClassifier, IndustryCodeMapper, SbuSplitter, VariableSetSelector, ResearchBriefWriter]
