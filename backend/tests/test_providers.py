import asyncio
import json
from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import HttpUrl, SecretStr, ValidationError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.access import provision
from app.intake import LeadInput, ingest
from app.main import app
from app.providers.adapters import DNS, RDAP, Firecrawl, Tavily, Website
from app.providers.contracts import CompanyRequest, Failure, Outcome, Result, Source
from app.providers.network import PublicHTTP, public_ip, target
from app.providers.service import ProviderService
from app.providers.store import usage
from app.settings import Settings

REQ = CompanyRequest(
    job_id=uuid4(),
    company_id=uuid4(),
    name="Synthetic",
    domain="example.org",
    website="https://example.org/",
)
IP = "93.184.216.34"


async def noop(host: str, delay: float) -> None:
    pass


async def public(host: str) -> list[str]:
    return [IP]


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.0.0.1",
        "169.254.169.254",
        "224.0.0.1",
        "0.0.0.0",
        "::1",
        "::ffff:127.0.0.1",
        "fe80::1",
        "ff02::1",
        "64:ff9b::7f00:1",
        "100.64.0.1",
    ],
)
def test_non_public(address: str) -> None:
    assert not public_ip(address)


@pytest.mark.parametrize(
    "url",
    [
        "file:///private",
        "https://name:pass@example.org",
        "http://example.org:22",
        "https://example.org\\@other.org",
    ],
)
def test_url_policy(url: str) -> None:
    with pytest.raises(Failure):
        target(url)


@pytest.mark.parametrize("mode", ["rebind", "redirect", "mixed"])
def test_rebinding_and_redirect(mode: str) -> None:
    async def check() -> None:
        calls: list[str] = []
        lookups = 0

        async def resolver(host: str) -> list[str]:
            nonlocal lookups
            lookups += 1
            if mode == "mixed":
                return [IP, "::1"]
            if host != "example.org" or (mode == "rebind" and lookups > 1):
                return ["127.0.0.1"]
            return [IP]

        def handler(req: httpx.Request) -> httpx.Response:
            assert req.url.host == IP and req.headers["Host"] == "example.org"
            assert req.extensions["sni_hostname"] == "example.org"
            calls.append(req.url.path)
            return (
                httpx.Response(404)
                if req.url.path == "/robots.txt"
                else httpx.Response(
                    302, headers={"Location": "http://internal.invalid/"}
                )
            )

        net = PublicHTTP(noop, 2, resolver, httpx.MockTransport(handler))
        with pytest.raises(Failure) as exc:
            await Website(net).fetch(REQ)
        assert exc.value.outcome == Outcome.BLOCKED
        assert (
            calls
            == {
                "mixed": [],
                "rebind": ["/robots.txt"],
                "redirect": ["/robots.txt", "/"],
            }[mode]
        )

    asyncio.run(check())


def test_website_and_domain_contracts() -> None:
    async def check() -> None:
        def handler(req: httpx.Request) -> httpx.Response:
            if req.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nDisallow: /restricted")
            if req.headers["Host"] == "rdap.org":
                return httpx.Response(
                    200,
                    json={
                        "ldhName": "EXAMPLE.ORG",
                        "objectClassName": "domain",
                        "events": [
                            {
                                "eventAction": "registration",
                                "eventDate": "2001-01-01T00:00:00Z",
                            }
                        ],
                        "entities": [{"redacted": "private contact"}],
                    },
                )
            return httpx.Response(
                200,
                headers={"content-type": "text/html"},
                content=b"<title>Example</title><script>private-script</script><p>Public text</p>",
            )

        net = PublicHTTP(noop, 2, public, httpx.MockTransport(handler))
        page, _ = await Website(net).fetch(REQ)
        assert page.sources[0].excerpt == "Example Public text"
        assert str(page.sources[0].url) == REQ.website
        with pytest.raises(Failure):
            await Website(net).fetch(
                REQ.model_copy(update={"website": "https://example.org/restricted"})
            )
        domain, _ = await DNS(net).fetch(REQ)
        assert domain.sources[0].excerpt == IP
        registration, _ = await RDAP(net).fetch(REQ)
        assert registration.sources[0].fields == {
            "domain": "example.org",
            "registered_at": "2001-01-01T00:00:00Z",
        }

    asyncio.run(check())


@pytest.mark.parametrize(
    ("status", "kind", "body", "redirect"),
    [
        (200, "application/octet-stream", b"binary", ""),
        (200, "text/html", b"x" * 512001, ""),
        (302, "text/plain", b"", "/"),
        (403, "text/plain", b"", ""),
    ],
    ids=["non-html", "oversize", "redirect-loop", "restricted"],
)
def test_crawler_bounds(status: int, kind: str, body: bytes, redirect: str) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(
            status, headers={"content-type": kind, "location": redirect}, content=body
        )

    net = PublicHTTP(noop, 2, public, httpx.MockTransport(handler))
    with pytest.raises(Failure) as exc:
        asyncio.run(Website(net).fetch(REQ))
    assert exc.value.outcome == Outcome.BLOCKED


def test_hosted_contracts() -> None:
    async def check() -> None:
        assert not Tavily(Settings()).available()
        with pytest.raises(ValidationError):
            Settings(free_only=False)
        config = Settings(
            tavily_free_plan_confirmed=True,
            tavily_monthly_limit=8,
            tavily_api_key=SecretStr("fixture"),
            firecrawl_free_plan_confirmed=True,
            firecrawl_monthly_limit=5,
            firecrawl_api_key=SecretStr("fixture"),
        )

        def handler(req: httpx.Request) -> httpx.Response:
            if req.url.path == "/robots.txt":
                return httpx.Response(404)
            payload = json.loads(req.content)
            assert req.headers["authorization"] == "Bearer fixture"
            if req.url.host == "api.tavily.com":
                assert (
                    payload["search_depth"] == "basic"
                    and payload["auto_parameters"] is False
                )
                assert payload["query"] == "Synthetic example.org"
                return httpx.Response(
                    200,
                    json={
                        "results": [
                            {
                                "title": "Example",
                                "url": "https://example.org",
                                "content": "Excerpt",
                            }
                        ],
                        "usage": {"credits": 1},
                    },
                )
            assert (
                payload["lockdown"]
                and payload["proxy"] == "basic"
                and not payload["parsers"]
            )
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "data": {
                        "metadata": {"sourceURL": REQ.website},
                        "markdown": "Public cached page",
                    },
                },
            )

        transport = httpx.MockTransport(handler)
        net = PublicHTTP(noop, 2, public, transport)
        for adapter, expected in (
            (Tavily(config, transport), 1),
            (Firecrawl(config, net, transport), 5),
        ):
            assert adapter.available()
            response, cost = await adapter.fetch(REQ)
            assert response.outcome == Outcome.OK and cost == expected

    asyncio.run(check())


class MeteredFixture:
    name = "tavily"
    capability = "search"
    max_cost = 1

    def __init__(self) -> None:
        self.calls = 0

    def available(self) -> bool:
        return True

    def cache_key(self, req: CompanyRequest) -> str:
        return req.name

    async def fetch(self, req: CompanyRequest) -> tuple[Result, int]:
        self.calls += 1
        await asyncio.sleep(0.02)
        return Result(
            outcome=Outcome.OK,
            sources=[
                Source.model_validate(
                    {
                        "url": "https://example.org",
                        "final_url": "https://example.org",
                        "title": "Fixture",
                        "excerpt": "Fixture",
                        "retrieved_at": datetime.now(UTC),
                    }
                )
            ],
        ), 1


def test_concurrent_quota_and_cache(isolated: None) -> None:
    async def check() -> None:
        config = Settings(tavily_monthly_limit=2, search_credits_per_job=1)
        engine = create_async_engine(config.database_url)
        service = ProviderService(engine, config)
        fixture = MeteredFixture()
        try:
            requests = []
            async with engine.begin() as conn:
                for i in range(6):
                    ids = await ingest(
                        conn,
                        LeadInput(company_name=f"Synthetic {i}"),
                        "fixture",
                        str(i),
                        None,
                    )
                    requests.append(ids.job_id)
            reqs = [await service.request(job) for job in requests]
            outcomes = await asyncio.gather(
                *(service.collect(req, fixture) for req in reqs)
            )
            assert sum(r.outcome == Outcome.OK for r in outcomes) == 2
            assert sum(r.outcome == Outcome.QUOTA for r in outcomes) == 4
            winner = reqs[
                next(i for i, r in enumerate(outcomes) if r.outcome == Outcome.OK)
            ]
            cached = await service.collect(winner, fixture)
            assert cached.cached and fixture.calls == 2
            async with engine.begin() as conn:
                await conn.execute(
                    text(
                        "UPDATE source_fetches SET expires_at=now()-interval '1 second'"
                    )
                )
            # Raise the monthly limit. The individual job and company ceiling still applies.
            config.tavily_monthly_limit = 10
            assert (await service.collect(winner, fixture)).outcome == Outcome.QUOTA
            config.search_credits_per_job = 2
            refreshed = await asyncio.gather(
                *(service.collect(winner, fixture) for _ in range(4))
            )
            assert any(r.outcome == Outcome.OK for r in refreshed)
            assert fixture.calls == 3
            async with engine.connect() as conn:
                report = next(
                    row
                    for row in await usage(conn, config)
                    if row["provider"] == "tavily"
                )
            assert report["charged"] == 3 and report["reserved"] == 0
        finally:
            await engine.dispose()

    asyncio.run(check())


def test_faults_and_ledger(isolated: None) -> None:
    async def check() -> None:
        config = Settings(
            tavily_monthly_limit=8,
            tavily_free_plan_confirmed=True,
            tavily_api_key=SecretStr("fixture"),
            firecrawl_monthly_limit=5,
            firecrawl_free_plan_confirmed=True,
            firecrawl_api_key=SecretStr("fixture"),
        )
        engine = create_async_engine(config.database_url)
        service = ProviderService(engine, config)
        try:
            async with engine.begin() as conn:
                ids = await ingest(
                    conn,
                    LeadInput(
                        company_name="Synthetic", website=HttpUrl("https://example.org")
                    ),
                    "fixture",
                    "fault",
                    None,
                )
            req = await service.request(ids.job_id)

            def timeout(request: httpx.Request) -> httpx.Response:
                raise httpx.ReadTimeout("fixture")

            assert (
                await service.collect(req, Tavily(config, httpx.MockTransport(timeout)))
            ).outcome == Outcome.TIMEOUT
            throttled = Tavily(
                config,
                httpx.MockTransport(
                    lambda _: httpx.Response(429, headers={"retry-after": "30"})
                ),
            )
            assert (await service.collect(req, throttled)).outcome == Outcome.RATE
            assert (await service.collect(req, throttled)).outcome == Outcome.RATE
            net = PublicHTTP(
                noop, 2, public, httpx.MockTransport(lambda _: httpx.Response(404))
            )
            miss = Firecrawl(
                config, net, httpx.MockTransport(lambda _: httpx.Response(404))
            )
            assert (await service.collect(req, miss)).outcome == Outcome.EMPTY
            async with engine.connect() as conn:
                totals = {r["provider"]: r for r in await usage(conn, config)}
            assert (
                totals["firecrawl"]["charged"] == 1
                and totals["firecrawl"]["remaining"] == 4
            )
            assert (
                totals["tavily"]["reserved"] == 2
                and totals["tavily"]["rate_limited"] == 2
            )
        finally:
            await engine.dispose()

    asyncio.run(check())
    token = asyncio.run(provision("fixture-reviewer", "analyst"))
    with TestClient(app) as client:
        assert client.get("/api/v1/providers/usage").status_code == 401
        response = client.get(
            "/api/v1/providers/usage", headers={"Authorization": "Bearer " + token}
        )
        assert response.status_code == 200 and "api_key" not in response.text
