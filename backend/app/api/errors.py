from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException

from app.core.errors import AppError
from app.core.logging import get_logger

log = get_logger("api")
CODES = {
    401: "unauthorised",
    404: "not_found",
    405: "method_not_allowed",
    413: "too_large",
    415: "wrong_type",
}


class ErrorBody(BaseModel):
    code: str
    message: str
    details: Any = None
    request_id: str


def reply(request: Request, status: int, code: str, message: str, details: Any = None) -> JSONResponse:
    request_id = getattr(request.state, "request_id", "unknown")
    body = ErrorBody(code=code, message=message, details=details, request_id=request_id)
    return JSONResponse(body.model_dump(mode="json"), status_code=status, headers={"X-Request-ID": request_id})


def install(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(request: Request, error: AppError) -> JSONResponse:
        if error.status >= 500:
            log.warning("api_error", code=error.code, message=error.message)
        return reply(request, error.status, error.code, error.message, error.details or None)

    @app.exception_handler(RequestValidationError)
    async def _invalid(request: Request, error: RequestValidationError) -> JSONResponse:
        details = [{"field": ".".join(map(str, e["loc"])), "problem": e["msg"]} for e in error.errors()]
        return reply(request, 422, "invalid_field", "Some fields are not valid", details)

    @app.exception_handler(HTTPException)
    async def _http(request: Request, error: HTTPException) -> JSONResponse:
        code = CODES.get(error.status_code, "http_error")
        return reply(request, error.status_code, code, str(error.detail))

    @app.exception_handler(Exception)
    async def _crash(request: Request, error: Exception) -> JSONResponse:
        log.error("api_crash", error=type(error).__name__, path=request.url.path)
        return reply(request, 500, "internal_error", "Something went wrong on our side")
