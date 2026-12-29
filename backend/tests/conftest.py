from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from app.contracts import CompanyProfile, Figure
from app.core.bootstrap import build_services
from app.core.config import read_yaml
from app.core.context import Context, Services
from app.core.registry import Registry
from app.core.settings import BACKEND_ROOT, DUMMY, Settings
from app.nlp.hub import ModelHub
from tests.doubles import FakeHub, FakeOllama, fill_with_doubles

os.environ["HF_HOME"] = str(Path(__file__).parents[1] / "data" / "models")
os.environ["HF_HUB_OFFLINE"] = "1"
# A failing test prints its values, so no real key may be within reach.
for _name in [n for n, f in Settings.model_fields.items() if f.annotation is SecretStr]:
    os.environ.pop(_name.upper(), None)


def make_settings(root: Path, **changes: Any) -> Settings:
    """Settings that never read the developer's own keys."""
    keys = [n for n, f in Settings.model_fields.items() if f.annotation is SecretStr]
    values: dict[str, Any] = dict.fromkeys(keys, SecretStr(DUMMY))
    values |= {
        "data_dir": root,
        "database_url": f"sqlite:///{(root / 'store.db').as_posix()}",
        "checkpoint_db": root / "checkpoints.db",
        "vector_dir": root / "index",
        "key_file": root / ".env",
        "engine_workers": 0,
        "small_models_enabled": False,
        "log_level": "ERROR",
    }
    return Settings(_env_file=None, **values | changes)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return make_settings(tmp_path)


@pytest.fixture
def make_services(tmp_path: Path) -> Iterator[Callable[..., Services]]:
    made: list[Services] = []

    def build(doubles: bool = False, ollama: Any = None, **changes: Any) -> Services:
        settings = make_settings(tmp_path, **changes.pop("settings", {}))
        registry = changes.pop("registry", None)
        if registry is None:
            registry = Registry(settings.architecture_file)
            if doubles:
                registry.load(["M01", "M02", "M25"])
                fill_with_doubles(registry)
            else:
                registry.load()
        services = build_services(settings, registry=registry, models=changes.pop("models", FakeHub()), **changes)
        services.qwen.client = ollama or FakeOllama(up=False)
        made.append(services)
        return services

    yield build
    for services in made:
        services.compute.close()
        services.qwen.cache.close()
        services.store.engine.dispose()


@contextmanager
def basic_services(root: Path) -> Iterator[Services]:
    """All real agents with two engine workers, without small models and without Qwen."""
    settings = make_settings(root, engine_workers=2)
    registry = Registry(settings.architecture_file)
    registry.load()
    made = build_services(settings, registry=registry)
    made.qwen.client = FakeOllama(up=False)
    yield made
    made.compute.close()
    made.qwen.cache.close()
    made.store.engine.dispose()


@pytest.fixture
def services(make_services: Callable[..., Services]) -> Services:
    return make_services()


@pytest.fixture
def context(services: Services) -> Callable[..., Context]:
    def build(agent_id: str, company: str = "co1", run: str = "run1", **changes: Any) -> Context:
        options = {"synthetic": True, "offline": True} | changes
        return Context(services, services.registry.get(agent_id).manifest, company, run, **options)

    return build


@pytest.fixture(scope="session")
def real_hub() -> ModelHub:
    """The real small models, loaded once for all model tests."""
    return ModelHub(Settings(_env_file=None), read_yaml(BACKEND_ROOT / "config" / "models.yaml"))


def make_profile(company_id: str = "co1", **changes: Any) -> CompanyProfile:
    values = {
        "net_sales": 210,
        "materials_cost": 118.4,
        "employee_cost": 33.7,
        "net_fixed_assets": 61.2,
        "power_fuel": 9.35,
    }
    figures = [
        Figure(field_id=k, value=str(v), unit="INR crore", currency="INR", period="FY2025") for k, v in values.items()
    ]
    base = {
        "company_id": company_id,
        "name": "Testbed Synthetic Bearings Pvt Ltd",
        "products": ["ball bearings"],
        "figures": figures,
        "synthetic": True,
    }
    return CompanyProfile(**base | changes)
