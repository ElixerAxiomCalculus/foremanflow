from __future__ import annotations

from urllib.parse import urlsplit

from fastapi import Request
from fastapi.responses import JSONResponse

from app.api.errors import reply
from app.core.settings import Settings

SAFE = {"GET", "HEAD", "OPTIONS"}


def host_name(header: str) -> str:
    """Host without its port; empty when the header is not one plain host."""
    try:
        parts = urlsplit(f"//{header}")
        valid = parts.port is None or parts.port > 0
    except ValueError:
        return ""
    plain = valid and not (parts.path or parts.query or parts.fragment or "@" in parts.netloc)
    return (parts.hostname or "") if plain else ""


def refusal(request: Request, settings: Settings) -> JSONResponse | None:
    """Stops other web pages from reaching this service through the user's browser."""
    hosts = request.headers.getlist("host")
    if len(hosts) != 1 or host_name(hosts[0]) not in settings.hosts:
        return reply(request, 421, "unknown_host", "This host name is not allowed")
    origins = request.headers.getlist("origin")
    if (settings.installed or request.method not in SAFE) and any(o not in settings.origins for o in origins):
        return reply(request, 403, "unknown_origin", "This origin is not in ALLOWED_ORIGINS")
    return None
