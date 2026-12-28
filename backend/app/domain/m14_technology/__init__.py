from app.domain.m14_technology.patent_agent import PatentAgent
from app.domain.m14_technology.process_technology_agent import ProcessTechnologyAgent
from app.domain.m14_technology.product_specification_agent import ProductSpecificationAgent
from app.domain.m14_technology.research_paper_agent import ResearchPaperAgent
from app.domain.m14_technology.standards_agent import StandardsAgent
from app.domain.m14_technology.technology_taxonomy_builder import TechnologyTaxonomyBuilder

AGENTS = [
    TechnologyTaxonomyBuilder,
    PatentAgent,
    ResearchPaperAgent,
    ProductSpecificationAgent,
    ProcessTechnologyAgent,
    StandardsAgent,
]
