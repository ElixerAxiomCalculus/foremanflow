from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import text

from app.api.deps import Runs, Svc

router = APIRouter(tags=["system"])


class Health(BaseModel):
    status: str
    store: str
    index: str
    small_models: dict[str, str]
    qwen: str
    sources: dict[str, str]


class AgentInfo(BaseModel):
    id: str
    name: str
    module: str
    kind: str
    method: str
    build_step: str
    status: str
    sub_agents: list[str]


class AgentList(BaseModel):
    built: int
    total: int
    agents: list[AgentInfo]


@router.get("/health")
async def health(svc: Svc, runs: Runs) -> Health:
    try:
        with svc.store.engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        store = "up"
    except Exception:
        store = "down"
    folder = svc.settings.resolve(svc.settings.vector_dir)
    index = "up" if folder.exists() and any(folder.iterdir()) else "empty"
    # An Ollama connection opened in this loop would hang when a run reuses it in its own.
    up = await asyncio.wrap_future(runs.submit(svc.qwen.available()))
    qwen = "up" if up else "template mode"
    table: dict[str, Any] = svc.config.load("sources")["sources"]
    sources = {name: "configured" if svc.fetcher.configured(name) else "not configured" for name in table}
    return Health(
        status="ok" if store == "up" else "degraded",
        store=store,
        index=index,
        small_models=svc.models.state(),
        qwen=qwen,
        sources=sources,
    )


@router.get("/agents")
def agents(svc: Svc) -> AgentList:
    rows = [AgentInfo(**row) for row in svc.registry.describe()]
    return AgentList(built=sum(r.status == "built" for r in rows), total=len(rows), agents=rows)
