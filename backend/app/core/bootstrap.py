from __future__ import annotations

from typing import Any

from app.contracts import RECORD_TYPES
from app.control.m02_gateway.prompt_registry import PromptStore
from app.core.compute import Compute
from app.core.config import Config
from app.core.context import Services
from app.core.fetching import Fetcher
from app.core.qwen import QwenGateway
from app.core.registry import Registry
from app.core.settings import Settings, home
from app.nlp.hub import ModelHub
from app.repository.db.migrations import daily, upgrade
from app.repository.db.session import make_engine
from app.repository.db.store import Store

__all__ = ["RECORD_TYPES", "build_services"]


def open_store(settings: Settings) -> Store:
    """Upgrades an older database first; a copy of today is kept in case the file is damaged later."""
    if settings.store_url.startswith("sqlite:///"):
        store, *others = settings.databases
        upgrade(store, others, settings.backup_dir)
        if home():
            daily(settings.databases, settings.backup_dir)
    return Store(make_engine(settings.store_url))


def build_services(settings: Settings, **overrides: Any) -> Services:
    """Wire the application; tests replace single parts through overrides."""
    config = overrides.get("config") or Config(settings.config_dir)
    store = overrides.get("store") or open_store(settings)
    registry = overrides.get("registry") or Registry(settings.architecture_file).load()
    qwen = overrides.get("qwen") or QwenGateway(
        settings, PromptStore(settings.prompt_dir), settings.data_path / "cache" / "qwen"
    )
    return Services(
        settings=settings,
        config=config,
        store=store,
        compute=overrides.get("compute") or Compute(settings.engine_workers, settings.engine_stall_seconds),
        qwen=qwen,
        models=overrides.get("models") or ModelHub(settings, config.load("models"), qwen.release),
        fetcher=overrides.get("fetcher") or Fetcher(settings, config, store),
        registry=registry,
    )
