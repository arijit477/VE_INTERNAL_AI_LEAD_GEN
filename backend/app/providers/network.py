"""Bounded reads with public DNS validation and address-pinned HTTP/TLS."""

import ipaddress
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin

import dns.asyncresolver
import dns.exception
import dns.resolver
import httpx
from protego import Protego

from app.providers.contracts import Failure, Outcome

AGENT = "VEIntelligenceBot"
MAX_BYTES = 512_000
Resolver = Callable[[str], Awaitable[list[str]]]
Throttle = Callable[[str, float], Awaitable[None]]


def target(raw: str) -> httpx.URL:
    try:
        url = httpx.URL(raw)
        if (
            url.scheme not in {"http", "https"}
            or not url.host
            or url.userinfo
            or url.port not in (None, 80 if url.scheme == "http" else 443)
            or "\\" in raw
            or "%" in url.host
            or len(raw) > 2048
            or any(ord(c) < 32 for c in raw)
        ):
            raise ValueError
        return url.copy_with(fragment=None)
    except (ValueError, httpx.InvalidURL) as exc:
        raise Failure(Outcome.BLOCKED) from exc


def public_ip(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address) and (
        ip.ipv4_mapped
        or ip.sixtofour
        or ip.teredo
        or ip.is_site_local
        or ip in ipaddress.ip_network("64:ff9b::/96")
        or ip in ipaddress.ip_network("64:ff9b:1::/48")
    ):
        return False
    return ip.is_global and not (
        ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or ip.is_loopback
        or ip.is_link_local
    )


async def resolve(host: str) -> list[str]:
    try:
        ipaddress.ip_address(host)
        return [host]
    except ValueError:
        pass
    if "." not in host.rstrip(".") or host.lower().rstrip(".").endswith(
        (".localhost", ".local", ".internal")
    ):
        raise Failure(Outcome.BLOCKED)
    try:
        answers = await dns.asyncresolver.resolve_name(
            host.rstrip(".") + ".", lifetime=5
        )
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer) as exc:
        raise Failure(Outcome.EMPTY) from exc
    except dns.exception.Timeout as exc:
        raise Failure(Outcome.TIMEOUT) from exc
    except dns.exception.DNSException as exc:
        raise Failure(Outcome.UNAVAILABLE) from exc
    return sorted(
        set(answers.addresses()),
        key=lambda addr: (ipaddress.ip_address(addr).version, addr),
    )


@dataclass
class Page:
    url: str
    status: int
    headers: httpx.Headers
    body: bytes


def check_status(status: int, headers: httpx.Headers) -> None:
    if status == 429 or status == 503:
        value = headers.get("retry-after", "")
        try:
            seconds = (
                int(value)
                if value.isdigit()
                else int(
                    (parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds()
                )
            )
        except (ValueError, TypeError, OverflowError):
            seconds = 30
        raise Failure(
            Outcome.RATE if status == 429 else Outcome.UNAVAILABLE,
            max(1, min(86400, seconds)),
        )
    if status in (401, 403, 402):
        raise Failure(Outcome.BLOCKED)
    if status in (404, 410):
        raise Failure(Outcome.EMPTY)
    if not 200 <= status < 300:
        raise Failure(Outcome.UNAVAILABLE)


class PublicHTTP:
    def __init__(
        self,
        throttle: Throttle,
        timeout: float,
        resolver: Resolver = resolve,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.throttle = throttle
        self.timeout = timeout
        self.resolver = resolver
        self.transport = transport

    async def addresses(self, host: str) -> list[str]:
        addresses = await self.resolver(host)
        if not addresses:
            raise Failure(Outcome.UNAVAILABLE)
        if not all(public_ip(ip) for ip in addresses):
            raise Failure(Outcome.BLOCKED)
        return addresses

    async def read(self, url: httpx.URL, types: set[str], delay: float = 1) -> Page:
        await self.throttle(url.host.lower(), delay)
        addresses = await self.addresses(url.host)
        # Fresh client per hop prevents cookie propagation and cross-host TLS connection reuse.
        async with (
            httpx.AsyncClient(
                transport=self.transport, trust_env=False, timeout=self.timeout
            ) as client,
            client.stream(
                "GET",
                url.copy_with(host=addresses[0]),
                follow_redirects=False,
                headers={
                    "Host": url.netloc.decode(),
                    "User-Agent": AGENT,
                    "Accept-Encoding": "identity",
                },
                extensions={"sni_hostname": url.raw_host.decode()},
            ) as res,
        ):
            data = bytearray()
            if res.status_code == 200:
                kind = res.headers.get("content-type", "").split(";")[0].strip().lower()
                if (
                    kind not in types
                    or res.headers.get("content-encoding", "identity").lower()
                    != "identity"
                ):
                    raise Failure(Outcome.BLOCKED)
                raw_len = res.headers.get("content-length")
                if raw_len is not None:
                    try:
                        if int(raw_len) > MAX_BYTES:
                            raise Failure(Outcome.BLOCKED)
                    except ValueError as exc:
                        raise Failure(Outcome.BLOCKED) from exc
                async for chunk in res.aiter_bytes(chunk_size=16384):
                    if len(data) + len(chunk) > MAX_BYTES:
                        raise Failure(Outcome.BLOCKED)
                    data.extend(chunk)
            return Page(str(url), res.status_code, res.headers, bytes(data))

    async def robots(self, url: httpx.URL) -> float:
        robot_url = url.copy_with(path="/robots.txt", query=None, fragment=None)
        page = await self.read(robot_url, {"text/plain"})
        if page.status in (404, 410):
            return 1
        check_status(page.status, page.headers)
        if page.status != 200:
            raise Failure(Outcome.BLOCKED)
        rules = Protego.parse(page.body.decode("utf-8", errors="replace"))
        if not rules.can_fetch(str(url), AGENT):
            raise Failure(Outcome.BLOCKED)
        delay = rules.crawl_delay(AGENT) or 1
        rate = rules.request_rate(AGENT)
        if rate:
            delay = max(delay, rate.seconds / max(1, rate.requests))
        return max(1, delay)

    async def get(
        self, raw: str, types: set[str], *, respect_robots: bool = True
    ) -> Page:
        url = target(raw)
        seen: set[str] = set()
        for _ in range(5):
            if str(url) in seen:
                break
            seen.add(str(url))
            delay = await self.robots(url) if respect_robots else 1
            page = await self.read(url, types, delay)
            if page.status in (301, 302, 303, 307, 308) and page.headers.get(
                "location"
            ):
                url = target(urljoin(str(url), page.headers["location"]))
                continue
            check_status(page.status, page.headers)
            return page
        raise Failure(Outcome.BLOCKED)
