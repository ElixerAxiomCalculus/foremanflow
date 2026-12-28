from __future__ import annotations

import secrets
from typing import Annotated

from fastapi import Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.contracts import CompanyProfile, RunState
from app.control.m01_orchestrator.service import RunService
from app.core.context import Services
from app.core.errors import NotFound, Unauthorised

bearer = HTTPBearer(auto_error=False)


def services(request: Request) -> Services:
    return request.app.state.services


def runs(request: Request) -> RunService:
    return request.app.state.runs


Svc = Annotated[Services, Depends(services)]
Runs = Annotated[RunService, Depends(runs)]
Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0, le=2**31 - 1)]


def require_token(svc: Svc, given: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> None:
    """Check the bearer token once a real one is set."""
    if not svc.settings.configured("api_token"):
        return
    expected = svc.settings.api_token.get_secret_value()
    if given is None or not secrets.compare_digest(given.credentials.encode(), expected.encode()):
        raise Unauthorised("a valid bearer token is required")


def company_or_404(svc: Services, company_id: str) -> CompanyProfile:
    found = svc.store.find(CompanyProfile, company_id=company_id)
    if not found:
        raise NotFound("company not found")
    return found[-1]


def run_or_404(svc: Services, run_id: str) -> RunState:
    state = svc.store.run(run_id)
    if state is None:
        raise NotFound("run not found")
    return state
