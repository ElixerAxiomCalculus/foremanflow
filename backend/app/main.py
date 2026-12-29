from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

import uvicorn
from fastapi import Depends, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api import companies, errors, evidence, groups, imports, intake, questions, report, runs, system
from app.api import settings as key_settings
from app.api.deps import require_token
from app.api.guard import refusal
from app.contracts import new_id
from app.control.m01_orchestrator.service import RunService
from app.core.bootstrap import build_services, open_store
from app.core.context import Services
from app.core.logging import get_logger, setup_logging
from app.core.settings import Settings, get_settings
from app.repository.db.migrations import DamagedDatabase, MigrationFailed, NewerDatabase
from app.version import VERSION


def create_app(settings: Settings | None = None, services: Services | None = None) -> FastAPI:
    settings = settings or (services.settings if services else get_settings())
    settings.check_exposure()
    setup_logging(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.services = services or build_services(settings)
        app.state.runs = RunService(app.state.services)
        app.state.runs.start()
        try:
            yield
        finally:
            app.state.runs.stop()
            if services is None:
                app.state.services.models.close()
                app.state.services.compute.close()

    # The description of the API needs no token, so an installed copy does not serve it.
    closed: dict[str, Any] = {"openapi_url": None} if settings.installed else {}
    app = FastAPI(title="ForemanFlow", version=VERSION, lifespan=lifespan, **closed)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "Last-Event-ID"],
    )

    @app.middleware("http")
    async def tag_request(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        request.state.request_id = new_id()
        response = refusal(request, settings) or await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    errors.install(app)
    guarded: list[Any] = [Depends(require_token)]
    for router in (
        system.router,
        companies.router,
        intake.router,
        groups.router,
        imports.router,
        runs.router,
        report.router,
        questions.router,
        evidence.router,
        key_settings.router,
    ):
        app.include_router(router, dependencies=guarded)
    return app


KEEP_ALIVE = 75


def serve(app: FastAPI, settings: Settings) -> None:
    """Loading a model can hold the process for some seconds, so an idle connection stays open for longer."""
    uvicorn.run(app, host=settings.api_host, port=settings.api_port, timeout_keep_alive=KEEP_ALIVE)


# The app shell reads the exit code and offers the way out that fits.
STOPS = {NewerDatabase: 20, MigrationFailed: 21, DamagedDatabase: 22}


def main() -> None:
    settings = get_settings()
    settings.check_exposure()
    app = create_app(settings)
    try:
        open_store(settings).engine.dispose()
    except tuple(STOPS) as error:
        get_logger("start").error("database_refused", reason=str(error))
        raise SystemExit(STOPS[type(error)]) from error
    serve(app, settings)


if __name__ == "__main__":
    main()
