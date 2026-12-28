from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, TypeVar

from app.contracts import AgentManifest, CompanyProfile, Record, RunState
from app.core.clock import Clock
from app.core.compute import Compute
from app.core.config import Config
from app.core.errors import Unavailable, UndeclaredAccess
from app.core.hashing import stable_hash
from app.core.logging import get_logger
from app.core.privacy import Confidential
from app.core.settings import Settings
from app.repository.db.store import SHARED, Store

if TYPE_CHECKING:
    from app.core.fetching import Fetched, Fetcher
    from app.core.qwen import QwenGateway
    from app.core.registry import Registry
    from app.nlp.hub import ModelHub

R = TypeVar("R", bound=Record)
log = get_logger("context")


@dataclass
class Services:
    """Shared infrastructure handed to every agent through its context."""

    settings: Settings
    config: Config
    store: Store
    compute: Compute
    qwen: QwenGateway
    models: ModelHub
    fetcher: Fetcher
    registry: Registry
    clock: Clock = field(default_factory=Clock)


@dataclass
class Context:
    """What one agent may see: declared record types of one company and run."""

    services: Services
    manifest: AgentManifest
    company_id: str | None
    run_id: str | None
    synthetic: bool = False
    offline: bool = False
    seed: int = 7

    @property
    def config(self) -> Config:
        return self.services.config

    @property
    def settings(self) -> Settings:
        return self.services.settings

    @property
    def clock(self) -> Clock:
        return self.services.clock

    @property
    def models(self) -> ModelHub:
        self._need_route("small")
        return self.services.models

    @property
    def qwen(self) -> QwenGateway:
        return self.services.qwen

    @property
    def compute(self) -> Callable[..., Awaitable[Any]]:
        return self.services.compute.call

    @property
    def compute_map(self) -> Callable[..., Awaitable[list[Any]]]:
        return self.services.compute.map

    def _need_route(self, route: str) -> None:
        if self.manifest.model_route != route:
            raise UndeclaredAccess(f"{self.manifest.id} has no {route} model route", agent=self.manifest.id)

    def check(self, kind: str, mode: str) -> None:
        allowed = self.manifest.reads if mode == "read" else self.manifest.writes
        if kind not in allowed:
            log.warning("undeclared_access", agent=self.manifest.id, mode=mode, record=kind)
            raise UndeclaredAccess(f"{self.manifest.id} did not declare {mode} of {kind}", agent=self.manifest.id)

    def read(self, kind: type[R], *, firm_id: str | None = None, history: bool = False) -> list[R]:
        self.check(kind.__name__, "read")
        return self.services.store.find(
            kind,
            company_id=self.company_id,
            run_id=self.run_id,
            firm_id=firm_id,
            synthetic=self.synthetic if kind is not CompanyProfile else None,
            history=history,
        )

    def resolve(self, record_id: str) -> Record | None:
        """One declared record by id, never from another company."""
        record = self.services.store.get(record_id)
        if record is None or record.company_id not in (None, self.company_id):
            return None
        self.check(record.record_type, "read")
        return record

    def latest(self, kind: type[R]) -> R | None:
        found = self.read(kind)
        return found[-1] if found else None

    def profile(self) -> CompanyProfile | None:
        return self.latest(CompanyProfile)

    def run_state(self) -> RunState | None:
        self.check("RunState", "read")
        return self.services.store.run(self.run_id) if self.run_id else None

    def adopt(self, record: Record) -> Record:
        """Stamp a new record with this run's ownership."""
        self.check(record.record_type, "write")
        shared = self.services.store.table_for(record).__tablename__ == "shared_records"
        changes: dict[str, Any] = {"synthetic": self.synthetic}
        if shared and record.company_id is None:
            changes["run_id"] = self.run_id
        else:
            changes |= {"company_id": self.company_id, "run_id": self.run_id}
        adopted = record.model_copy(update=changes)
        if record.record_type in SHARED:
            adopted = adopted.model_copy(update={"id": content_id(adopted)})
        return adopted

    async def fetch(self, url: str, source_id: str, **options: Any) -> Fetched:
        """Fetch through the guarded client, with this company's words blocked."""
        if self.offline:
            raise Unavailable("the run is offline")
        return await self.services.fetcher.get(url, source_id, terms=self.confidential_terms(), **options)

    async def robots(self, url: str) -> str:
        return await self.services.fetcher.robots(url)

    def confidential_terms(self) -> Confidential | None:
        found = self.services.store.find(CompanyProfile, company_id=self.company_id) if self.company_id else []
        return Confidential.of(found[-1]) if found else None


def content_id(record: Record) -> str:
    """Same content gives the same id, so nothing is stored twice."""
    volatile = {"id", "created_at", "run_id", "fetched_at"}
    data = record.model_dump(mode="json", exclude=volatile)
    if isinstance(data.get("provenance"), dict):
        data["provenance"].pop("extracted_at", None)
    return stable_hash([record.record_type, data])[:40]
