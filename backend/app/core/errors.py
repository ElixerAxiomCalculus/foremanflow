from __future__ import annotations

from typing import Any


class AppError(Exception):
    code = "internal_error"
    status = 500
    error_class = "bug"

    def __init__(self, message: str, **details: Any) -> None:
        super().__init__(message)
        self.message = message
        self.details = details


class NotFound(AppError):
    code, status = "not_found", 404


class OutOfOrder(AppError):
    code, status = "out_of_order", 409


class TooLarge(AppError):
    code, status = "too_large", 413


class WrongType(AppError):
    code, status = "wrong_type", 415


class InvalidField(AppError):
    code, status = "invalid_field", 422


class Unavailable(AppError):
    code, status, error_class = "dependency_down", 503, "dependency_down"


class Unauthorised(AppError):
    code, status = "unauthorised", 401


class UndeclaredAccess(AppError):
    code, error_class = "undeclared_access", "contract"


class PolicyDenied(AppError):
    code, status, error_class = "policy_denied", 403, "policy_denied"


class RateLimited(AppError):
    code, status, error_class = "rate_limited", 503, "rate_limited"


class NotConfigured(AppError):
    code, status, error_class = "not_configured", 503, "not_configured"


class BudgetExceeded(AppError):
    code, error_class = "budget_exceeded", "budget"


class ModelRefused(AppError):
    code, status, error_class = "model_refused", 403, "contract"
