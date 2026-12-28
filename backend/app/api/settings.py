from __future__ import annotations

import re
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.acquisition.m07_fetch.connectors import trial
from app.api.deps import Svc
from app.core.context import Services
from app.core.errors import InvalidField, NotFound
from app.core.keys import clean, save
from app.core.limits import GB, limit_of, reviewed_limit
from app.core.settings import DUMMY, Settings

router = APIRouter(prefix="/settings", tags=["settings"])
KIND = "source_test"
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# Setting, unit, size of the unit in sources.yaml, and the period of the limit.
LIMITS = {"openalex": ("openalex_daily_usd", "USD", 1.0, "day"), "epo_ops": ("epo_weekly_gb", "GB", GB, "week")}


class SourceLimit(BaseModel):
    amount: float
    free: float
    unit: str
    period: str


class SourceTest(BaseModel):
    result: Literal["works", "refused", "busy", "unreachable", "not_set"]
    message: str
    at: str


class SourceState(BaseModel):
    source: str
    name: str
    status: Literal["set", "not set", "waiting"]
    fields: list[str]
    waiting_since: str | None = None
    last_test: SourceTest | None = None
    limit: SourceLimit | None = None


class SourceList(BaseModel):
    sources: list[SourceState]


class SourceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["save", "remove", "wait"] = "save"
    values: dict[str, SecretStr] = Field(default_factory=dict, max_length=4)
    limit: float | None = Field(default=None, gt=0, le=1000)


def row_of(svc: Services, source: str) -> dict[str, Any]:
    if source not in trial.QUESTIONS:
        raise NotFound("source not found")
    return dict(svc.config.load("sources")["sources"][source])


def waiting(settings: Settings) -> set[str]:
    return {s for s in settings.sources_waiting.split(",") if s}


def state_of(svc: Services, source: str) -> SourceState:
    row, settings = row_of(svc, source), svc.settings
    history = [t for t in svc.store.traces(None, kinds=(KIND,)) if t["payload"].get("source") == source]
    last = history[-1] if history else None
    is_set = settings.configured(*row["keys"])
    waits = not is_set and source in waiting(settings)
    limit = None
    if source in LIMITS:
        _, unit, size, period = LIMITS[source]
        limit = SourceLimit(
            amount=limit_of(source, svc.config, settings) / size,
            free=reviewed_limit(source, svc.config) / size,
            unit=unit,
            period=period,
        )
    # A new key makes the result of the old one worthless.
    tested = last if last and last["status"] not in ("changed", "waiting") else None
    since = next((t["created_at"] for t in reversed(history) if t["status"] == "waiting"), None)
    return SourceState(
        source=source,
        name=row["name"],
        status="set" if is_set else "waiting" if waits else "not set",
        fields=row["keys"],
        waiting_since=since if waits else None,
        last_test=SourceTest(result=tested["status"], message=tested["payload"]["message"], at=tested["created_at"])
        if tested
        else None,
        limit=limit,
    )


def new_values(source: str, fields: list[str], given: dict[str, SecretStr]) -> dict[str, str]:
    if unknown := sorted(set(given) - set(fields)):
        raise InvalidField("These fields do not belong to this source", fields=unknown)
    out = {name: clean(value.get_secret_value(), name) for name, value in given.items()}
    if out and (set(out) != set(fields) or not all(out.values())):
        raise InvalidField("Every field of this source is needed", fields=[n for n in fields if not out.get(n)])
    for name, value in out.items():
        if name == "sec_contact_email" and not EMAIL.match(value):
            raise InvalidField("This is not an email address", field=name)
        if name != "sec_contact_name" and not (value.isascii() and " " not in value):
            raise InvalidField("A key has no spaces or special letters", field=name)
    return out


@router.get("/sources")
def sources(svc: Svc) -> SourceList:
    """Whether each key is there, never the key."""
    return SourceList(sources=[state_of(svc, s) for s in trial.QUESTIONS])


@router.post("/sources/{source}")
def change_source(source: str, body: SourceIn, svc: Svc) -> SourceState:
    """Save or remove the keys of one source, or note that the account is being checked."""
    fields, settings = row_of(svc, source)["keys"], svc.settings
    if body.action != "save" and (body.values or body.limit is not None):
        raise InvalidField("Values can only be sent with the action save")
    lines: dict[str, str | None] = {}
    live: dict[str, Any] = {}
    if body.action == "remove":
        lines, live = dict.fromkeys(fields), {name: SecretStr(DUMMY) for name in fields}
    found = new_values(source, fields, body.values)
    lines |= found
    live |= {name: SecretStr(value) for name, value in found.items()}
    if "limit" in body.model_fields_set:
        if source not in LIMITS:
            raise InvalidField("This source has no limit to set", field="limit")
        name, unit, size, _ = LIMITS[source]
        free = reviewed_limit(source, svc.config) / size
        if body.limit is not None and body.limit < free:
            raise InvalidField(f"The limit cannot be lower than {free:g} {unit}", field="limit")
        lines[name], live[name] = None if body.limit is None else f"{body.limit!r}", body.limit
    waits = waiting(settings) - {source} | ({source} if body.action == "wait" else set())
    if waits != waiting(settings) and (found or body.action != "save"):
        live["sources_waiting"] = ",".join(sorted(waits))
        lines["sources_waiting"] = live["sources_waiting"] or None
    if not lines:
        raise InvalidField("There is nothing to save")
    save(settings.resolve(settings.key_file), lines)
    # The one settings object is shared, so running work uses the new values at once.
    for name, value in live.items():
        setattr(settings, name, value)
    if found or body.action != "save":
        status = "waiting" if body.action == "wait" else "changed"
        svc.store.trace(run_id=None, kind=KIND, status=status, payload={"source": source})
    return state_of(svc, source)


@router.post("/sources/{source}/test")
async def test_source(source: str, svc: Svc) -> SourceState:
    """One small real request with the saved key."""
    row_of(svc, source)
    result, message = await trial.ask(svc, svc.registry.get("M07.1").manifest, source)
    svc.store.trace(run_id=None, kind=KIND, status=result, payload={"source": source, "message": message})
    return state_of(svc, source)
