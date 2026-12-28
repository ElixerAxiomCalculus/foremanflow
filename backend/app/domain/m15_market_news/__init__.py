from app.domain.m15_market_news.market_size_agent import MarketSizeAgent
from app.domain.m15_market_news.news_event_agent import NewsEventAgent
from app.domain.m15_market_news.price_cost_index_agent import PriceCostIndexAgent
from app.domain.m15_market_news.source_credibility_rater import SourceCredibilityRater
from app.domain.m15_market_news.trade_policy_agent import TradePolicyAgent

AGENTS = [NewsEventAgent, SourceCredibilityRater, MarketSizeAgent, PriceCostIndexAgent, TradePolicyAgent]
