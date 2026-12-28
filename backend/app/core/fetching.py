from __future__ import annotations

import asyncio
import ipaddress
import socket
import unicodedata
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlsplit

import filetype
import httpcore
import httpx
from aiolimiter import AsyncLimiter

from app.control.m02_gateway.source_policy import allow_listed
from app.core.config import Config
from app.core.errors import NotConfigured, PolicyDenied, RateLimited, TooLarge, Unavailable
from app.core.logging import get_logger
from app.core.privacy import Confidential, leak_in
from app.core.settings import Settings
from app.repository.db.store import Store

log = get_logger("fetch")
Resolver = Callable[[str], Awaitable[list[str]]]
REDIRECTS = {301, 302, 303, 307, 308}
BLOCKED = {401, 403, 451}
BUSY = {429, 503}
FAULTS = {500, 502, 504}


@dataclass(frozen=True)
class Fetched:
    url: str
    status: int
    headers: dict[str, str]
    content: bytes
    mime: str
    licence: str
    tier: int
    redirects: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")


async def resolve_host(host: str) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    return sorted({str(info[4][0]) for info in infos})


def public_address(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    mapped = getattr(ip, "ipv4_mapped", None)
    return (mapped or ip).is_global and not ip.is_multicast


class PinnedBackend(httpcore.AsyncNetworkBackend):
    """Connects only to an address that was checked as public."""

    def __init__(self, resolver: Resolver) -> None:
        self.resolver = resolver
        self.inner = httpcore.AnyIOBackend()

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[Any] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        addresses = await self.resolver(host)
        if not addresses or not all(public_address(a) for a in addresses):
            raise PolicyDenied("host resolves to a private address", host=host)
        return await self.inner.connect_tcp(addresses[0], port, timeout, local_address, socket_options)

    async def connect_unix_socket(self, *_: Any, **__: Any) -> httpcore.AsyncNetworkStream:
        raise PolicyDenied("local sockets are not allowed")

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds)


def pinned_transport(resolver: Resolver) -> httpx.AsyncHTTPTransport:
    transport = httpx.AsyncHTTPTransport(retries=0)
    transport._pool = httpcore.AsyncConnectionPool(
        ssl_context=httpx.create_ssl_context(), max_connections=10, network_backend=PinnedBackend(resolver)
    )
    return transport


class Fetcher:
    """The only way out of the application."""

    def __init__(
        self,
        settings: Settings,
        config: Config,
        store: Store,
        resolver: Resolver = resolve_host,
        backoff: float = 1.0,
    ) -> None:
        self.settings = settings
        self.table = config.load("sources")
        self.store = store
        self.resolver = resolver
        self.backoff = backoff
        self._limits: dict[tuple[int, str], AsyncLimiter] = {}
        self._robots: dict[str, str] = {}

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=pinned_transport(self.resolver),
            timeout=self.table["defaults"]["timeout_s"],
            follow_redirects=False,
            trust_env=False,
        )

    def configured(self, source_id: str) -> bool:
        return self.settings.configured(*self.table["sources"][source_id]["keys"])

    def limiter(self, host: str, source: dict[str, Any]) -> AsyncLimiter:
        """One queue per domain and event loop."""
        key = (id(asyncio.get_running_loop()), host)
        if key not in self._limits:
            self._limits[key] = AsyncLimiter(source["rate"]["requests"], source["rate"]["seconds"])
        return self._limits[key]

    async def check(self, url: str, source_id: str) -> dict[str, Any]:
        """Refuse unlisted hosts, private addresses and blocked sites."""
        found = allow_listed(self.table, url, source_id)
        host = urlsplit(url).hostname or ""
        if found is None:
            self.audit("denied", url, source_id, "not on the allow-list")
            raise PolicyDenied("host is not on the reviewed allow-list", host=host)
        try:
            addresses = [host] if _is_ip(host) else await self.resolver(host)
        except OSError as error:
            raise Unavailable("host name did not resolve", host=host) from error
        if not addresses or not all(public_address(a) for a in addresses):
            self.audit("denied", url, source_id, "private address")
            raise PolicyDenied("host resolves to a private address", host=host)
        if self.store.counter(f"blocked:{host}"):
            raise PolicyDenied("the site refused us before and stays blocked", host=host)
        return dict(self.table["sources"][found])

    def audit(self, status: str, url: str, source_id: str, reason: str = "") -> None:
        parts = urlsplit(url)
        self.store.trace(
            run_id=None,
            kind="outbound",
            status=status,
            payload={"source": source_id, "host": parts.hostname, "path": parts.path, "reason": reason},
        )

    async def get(
        self,
        url: str,
        source_id: str,
        *,
        terms: Confidential | None = None,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        method: str = "GET",
        data: dict[str, str] | None = None,
        accept: tuple[str, ...] = (),
        auth: tuple[str, str] | None = None,
        max_bytes: int | None = None,
    ) -> Fetched:
        full = str(httpx.URL(url, params=params)) if params else url
        source = await self.check(full, source_id)
        if not self.configured(source_id):
            raise NotConfigured(f"{source['name']} has no key yet", source=source_id)
        sent = {"User-Agent": self.user_agent(source_id), **(headers or {})}
        if terms:
            for part in (full, str(headers or {}), str(data or {})):
                if hit := leak_in(part, terms):
                    self.audit("denied", "", source_id, f"confidential {hit}")
                    raise PolicyDenied("request holds confidential company data", kind=hit)
        cap = max_bytes or int(self.table["defaults"]["max_bytes"])
        seen: list[str] = []
        async with self.client() as client:
            current = full
            while True:
                response = await self._send(client, current, source_id, source, method, sent, data, auth, cap)
                if response.status not in REDIRECTS:
                    break
                target = urljoin(current, response.headers.get("location", ""))
                await self.check(target, source_id)
                if terms and leak_in(target, terms):
                    raise PolicyDenied("redirect holds confidential company data")
                seen.append(target)
                if len(seen) > self.table["defaults"]["max_redirects"]:
                    raise PolicyDenied("too many redirects")
                if urlsplit(target).hostname != urlsplit(current).hostname:
                    sent = {"User-Agent": sent["User-Agent"]}
                    auth, data, method = None, None, "GET"
                current = target
        if accept and response.mime not in accept:
            raise PolicyDenied("file type is not accepted", mime=response.mime)
        return Fetched(
            current,
            response.status,
            response.headers,
            response.content,
            response.mime,
            source["licence"],
            source["tier"],
            seen,
        )

    def user_agent(self, source_id: str) -> str:
        if source_id == "sec_edgar":
            name = self.settings.sec_contact_name.get_secret_value()
            # A header holds plain letters only, so accents are taken off.
            plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
            return f"{plain} {self.settings.sec_contact_email.get_secret_value()}".strip()
        return str(self.table["defaults"]["user_agent"])

    async def _send(
        self,
        client: httpx.AsyncClient,
        url: str,
        source_id: str,
        source: dict[str, Any],
        method: str,
        headers: dict[str, str],
        data: dict[str, str] | None,
        auth: tuple[str, str] | None,
        cap: int,
    ) -> Fetched:
        host = urlsplit(url).hostname or ""
        for attempt in range(4):
            async with self.limiter(host, source):
                try:
                    async with client.stream(method, url, headers=headers, data=data, auth=auth) as response:
                        status = response.status_code
                        if status in BLOCKED and source["kind"] == "site":
                            self.store.count_up(f"blocked:{host}")
                            raise PolicyDenied("the site refused the request", status=status)
                        if status not in BUSY and not (status in FAULTS and attempt < 3):
                            body = await self._body(response, cap)
                            self.audit("sent", url, source_id)
                            kind = filetype.guess_mime(body[:4096])
                            declared = response.headers.get("content-type", "").split(";")[0].strip()
                            return Fetched(
                                url,
                                status,
                                dict(response.headers),
                                body,
                                kind or declared,
                                source["licence"],
                                source["tier"],
                            )
                        wait = _retry_after(
                            response.headers.get("retry-after"), self.backoff * source.get("patience", 1) * 2**attempt
                        )
                except httpx.TimeoutException as error:
                    raise TimeoutError(f"{host} timed out") from error
                except httpx.HTTPError as error:
                    raise Unavailable(f"{host} could not be reached", kind=type(error).__name__) from error
            self.audit("backoff", url, source_id, str(status))
            if attempt < 3:
                await asyncio.sleep(wait)
        raise RateLimited(f"{host} asked us to slow down", host=host)

    async def _body(self, response: httpx.Response, cap: int) -> bytes:
        if int(response.headers.get("content-length") or 0) > cap:
            raise TooLarge("file is larger than the limit", limit=cap)
        chunks, size = [], 0
        async for chunk in response.aiter_bytes():
            size += len(chunk)
            if size > cap:
                raise TooLarge("file is larger than the limit", limit=cap)
            chunks.append(chunk)
        return b"".join(chunks)

    async def robots(self, url: str) -> str:
        """robots.txt of a site, kept for the life of the process."""
        parts = urlsplit(url)
        host = f"https://{parts.hostname}"
        if host not in self._robots:
            source_id = allow_listed(self.table, url) or ""
            got = await self.get(f"{host}/robots.txt", source_id)
            if got.status >= 500:
                raise Unavailable("robots.txt could not be read", host=host)
            self._robots[host] = got.text if got.status == 200 else ""
        return self._robots[host]


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def _retry_after(header: str | None, default: float) -> float:
    try:
        return min(60.0, float(header)) if header else default
    except ValueError:
        return default
