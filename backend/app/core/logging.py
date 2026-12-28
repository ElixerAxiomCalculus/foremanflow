from __future__ import annotations

import logging
from collections.abc import MutableMapping
from typing import Any

import structlog
from pydantic import SecretStr

from app.core.settings import Settings, is_real


def _mask_secrets(settings: Settings) -> Any:
    """Reads the keys at each line, because the user can change them while the program runs."""

    def processor(_: Any, __: str, event: MutableMapping[str, Any]) -> MutableMapping[str, Any]:
        secrets = [v.get_secret_value() for _, v in settings if isinstance(v, SecretStr) and is_real(v)]
        for key, value in event.items():
            if isinstance(value, str):
                for secret in secrets:
                    value = value.replace(secret, "***")
                event[key] = value
        return event

    return processor


def setup_logging(settings: Settings) -> None:
    level = getattr(logging, settings.log_level.upper(), logging.INFO)
    logging.basicConfig(level=level, format="%(message)s")
    for noisy in ("httpx", "httpcore", "urllib3", "sentence_transformers", "docling"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            _mask_secrets(settings),
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str) -> Any:
    return structlog.get_logger(component=name)
