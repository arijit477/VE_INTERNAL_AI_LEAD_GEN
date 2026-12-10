"""Public company requests only. Provider response text remains untrusted data."""

import json
from datetime import UTC, datetime
from typing import Any

import httpx
from bs4 import BeautifulSoup
from pydantic import AnyUrl, ValidationError

from app.providers.contracts import CompanyRequest, Failure, Outcome, Result, Source
from app.providers.network import MAX_BYTES, PublicHTTP, check_status, target
from app.settings import Settings


def source(url: str, final: str, title: str, excerpt: str, **fields: str) -> Source:
    return Source(
        url=AnyUrl(url),
        final_url=AnyUrl(final),
        title=title[:300],
        excerpt=excerpt[:4000],
        retrieved_at=datetime.now(UTC),
        fields=fields,
    )


def result(sources: list[Source], cost: int = 0) -> tuple[Result, int]:
    return Result(
        outcome=Outcome.OK if sources else Outcome.EMPTY, sources=sources
    ), cost


def website(req: CompanyRequest) -> str:
    if not req.website:
        raise Failure(Outcome.EMPTY)
    return str(target(req.website))


class Website:
    name = "website"
    capability = "crawl"
    max_cost = 0

    def __init__(self, net: PublicHTTP):
        self.net = net

    def available(self) -> bool:
        return True

    def cache_key(self, req: CompanyRequest) -> str:
        return website(req)

    async def fetch(self, req: CompanyRequest) -> tuple[Result, int]:
        url = website(req)
        page = await self.net.get(url, {"text/html", "application/xhtml+xml"})
        soup = BeautifulSoup(page.body, "html.parser")
        for element in soup(["script", "style", "template", "noscript"]):
            element.decompose()
        title = soup.title.get_text(" ", strip=True) if soup.title else ""
        excerpt = " ".join(soup.stripped_strings)
        if not excerpt:
            return result([])
        return result(
            [source(url, page.url, title, excerpt, http_status=str(page.status))]
        )


class DNS:
    name = "dns"
    capability = "domain"
    max_cost = 0

    def __init__(self, net: PublicHTTP):
        self.net = net

    def available(self) -> bool:
        return True

    def cache_key(self, req: CompanyRequest) -> str:
        if not req.domain:
            raise Failure(Outcome.EMPTY)
        return req.domain

    async def fetch(self, req: CompanyRequest) -> tuple[Result, int]:
        domain = self.cache_key(req)
        addresses = await self.net.addresses(domain)
        url = f"dns:{domain}"
        return result(
            [
                source(
                    url,
                    url,
                    "DNS address lookup",
                    ", ".join(addresses[:16]),
                    source_type="dns_lookup",
                    queried_host=domain,
                )
            ]
        )


class RDAP(DNS):
    name = "rdap"

    async def fetch(self, req: CompanyRequest) -> tuple[Result, int]:
        domain = self.cache_key(req)
        url = f"https://rdap.org/domain/{domain}"
        page = await self.net.get(
            url, {"application/rdap+json", "application/json"}, respect_robots=False
        )
        data = json.loads(page.body)
        if (
            data.get("objectClassName") != "domain"
            or data.get("ldhName", "").lower() != domain.lower()
        ):
            raise Failure(Outcome.INVALID)
        fields = {"domain": domain}
        for item in data.get("events", []):
            if item.get("eventAction") == "registration":
                fields["registered_at"] = str(item.get("eventDate", ""))[:80]
                break
        return result(
            [source(url, page.url, "Domain registration record", domain, **fields)]
        )


class Hosted:
    def __init__(
        self, config: Settings, transport: httpx.AsyncBaseTransport | None = None
    ):
        self.config = config
        self.transport = transport

    async def post(
        self, endpoint: str, token: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        async with (
            httpx.AsyncClient(
                timeout=self.config.provider_timeout_seconds,
                trust_env=False,
                transport=self.transport,
            ) as client,
            client.stream(
                "POST",
                endpoint,
                json=payload,
                headers={
                    "Authorization": "Bearer " + token,
                    "Accept-Encoding": "identity",
                },
            ) as response,
        ):
            check_status(response.status_code, response.headers)
            if response.headers.get("content-encoding", "identity") != "identity":
                raise Failure(Outcome.INVALID)
            raw_len = response.headers.get("content-length")
            if raw_len is not None:
                try:
                    if int(raw_len) > MAX_BYTES:
                        raise Failure(Outcome.INVALID)
                except ValueError as exc:
                    raise Failure(Outcome.INVALID) from exc
            data = bytearray()
            async for chunk in response.aiter_bytes(chunk_size=16384):
                if len(data) + len(chunk) > MAX_BYTES:
                    raise Failure(Outcome.INVALID)
                data.extend(chunk)
        parsed = json.loads(data)
        if not isinstance(parsed, dict):
            raise Failure(Outcome.INVALID)
        return parsed


class Tavily(Hosted):
    name = "tavily"
    capability = "search"
    max_cost = 1

    def available(self) -> bool:
        return bool(
            self.config.tavily_free_plan_confirmed
            and self.config.tavily_monthly_limit
            and self.config.tavily_api_key.get_secret_value()
        )

    def cache_key(self, req: CompanyRequest) -> str:
        return " ".join(s for s in (req.name, req.domain) if s)

    async def fetch(self, req: CompanyRequest) -> tuple[Result, int]:
        data = await self.post(
            "https://api.tavily.com/search",
            self.config.tavily_api_key.get_secret_value(),
            {
                "query": self.cache_key(req),
                "search_depth": "basic",
                "auto_parameters": False,
                "max_results": 5,
                "include_usage": True,
                "include_answer": False,
                "include_raw_content": False,
            },
        )
        if not isinstance(data.get("results"), list):
            raise Failure(Outcome.INVALID)
        sources = []
        for item in data["results"][:5]:
            try:
                url = str(target(item["url"]))
                sources.append(
                    source(
                        url,
                        url,
                        item["title"],
                        item["content"],
                        source_type="search_snippet",
                    )
                )
            except (KeyError, TypeError, Failure, ValidationError):
                continue
        return result(sources, data.get("usage", {}).get("credits", 1))


class Firecrawl(Hosted):
    name = "firecrawl"
    capability = "crawl"
    # Lockdown mode serves an existing cached page. A hit costs five credits.
    max_cost = 5

    def __init__(
        self,
        config: Settings,
        net: PublicHTTP,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        super().__init__(config, transport)
        self.net = net

    def available(self) -> bool:
        return bool(
            self.config.firecrawl_free_plan_confirmed
            and self.config.firecrawl_monthly_limit
            and self.config.firecrawl_api_key.get_secret_value()
        )

    def cache_key(self, req: CompanyRequest) -> str:
        return website(req)

    async def fetch(self, req: CompanyRequest) -> tuple[Result, int]:
        url = target(website(req))
        if url.query:
            raise Failure(Outcome.BLOCKED, spent=0)
        try:
            await self.net.robots(url)
        except Failure as exc:
            raise Failure(exc.outcome, exc.cooldown, spent=0) from exc
        try:
            data = await self.post(
                "https://api.firecrawl.dev/v2/scrape",
                self.config.firecrawl_api_key.get_secret_value(),
                {
                    "url": str(url),
                    "formats": ["markdown"],
                    "lockdown": True,
                    "proxy": "basic",
                    "parsers": [],
                    "maxAge": self.config.website_cache_days * 86400000,
                    "onlyMainContent": True,
                },
            )
        except Failure as exc:
            if exc.outcome == Outcome.EMPTY:
                return result([], 1)
            raise
        if data.get("success") is not True:
            raise Failure(Outcome.INVALID)
        meta = data["data"]["metadata"]
        final = str(target(meta.get("url") or meta["sourceURL"]))
        if final != str(url):
            raise Failure(Outcome.BLOCKED)
        return result(
            [
                source(
                    str(url),
                    final,
                    meta.get("title", ""),
                    data["data"]["markdown"],
                    source_type="provider_cached_page",
                )
            ],
            self.max_cost,
        )
