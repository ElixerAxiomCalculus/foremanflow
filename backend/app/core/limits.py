from __future__ import annotations

from app.core.config import Config
from app.core.settings import Settings

GB = 1e9


def reviewed_limit(source_id: str, config: Config) -> float:
    """The limit that fits a free account, from sources.yaml."""
    name = {"openalex": "daily_budget_usd", "epo_ops": "weekly_bytes"}[source_id]
    return float(config.get("sources", "sources", source_id, name))


def limit_of(source_id: str, config: Config, settings: Settings) -> float:
    """The user's own limit when there is one."""
    if source_id == "openalex" and settings.openalex_daily_usd is not None:
        return settings.openalex_daily_usd
    if source_id == "epo_ops" and settings.epo_weekly_gb is not None:
        return settings.epo_weekly_gb * GB
    return reviewed_limit(source_id, config)
