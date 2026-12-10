import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.access import RateLimiter
from app.agents.business import BusinessActivityInvestigator
from app.agents.legal import LegalReport
from app.agents.reputation import ReputationReport
from app.agents.website import WebsiteInvestigator, WebsiteReport
from app.main import build_app, parse_allowed_origins
from app.providers.contracts import CompanyRequest, Failure, Outcome
from app.providers.llm.providers import (
    DisabledLLMProvider,
    EvidenceSnippet,
    FallbackLLMProvider,
    GroqProvider,
    select_llm_provider,
)
from app.providers.network import MAX_BYTES, PublicHTTP
from app.providers.registry.contracts import RegistryOutcome
from app.settings import Settings

SAMPLE_SCHEMA: dict[str, object] = {
    "offerings": ["string"],
    "claims": [
        {
            "field": "string",
            "value": "string",
            "status": "self_reported|corroborated|inferred",
            "evidence_ids": ["uuid"],
            "rationale": "string",
        }
    ],
}


def _snippets() -> tuple[EvidenceSnippet, EvidenceSnippet]:
    return (
        EvidenceSnippet(
            evidence_id=uuid4(),
            source_type="website_home",
            url="https://acme.example.org/",
            title="Acme Cloud",
            excerpt="Acme builds enterprise cloud data platforms.",
        ),
        EvidenceSnippet(
            evidence_id=uuid4(),
            source_type="crm_inquiry",
            url="internal://crm/1",
            title="Private Lead Note",
            excerpt="SECRET_CRM_BUDGET_90000",
        ),
    )


def _groq_json_response(model_label: str, ev_id: str) -> httpx.Response:
    content = (
        f'{{"offerings": ["{model_label}"], "claims": ['
        f'{{"field": "service_focus", "value": "{model_label}", '
        f'"status": "self_reported", "evidence_ids": ["{ev_id}"], '
        f'"rationale": "Extracted from website"}}]}}'
    )
    return httpx.Response(
        200, json={"choices": [{"message": {"content": content}}]}
    )


def test_groq_primary_success_and_private_data_filtering(
    caplog: pytest.LogCaptureFixture,
) -> None:
    pub, priv = _snippets()
    captured_bodies: list[str] = []
    captured_models: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        body = request.content.decode()
        captured_bodies.append(body)
        import json

        captured_models.append(json.loads(body)["model"])
        return _groq_json_response("Primary Offering", str(pub.evidence_id))

    settings = Settings(
        llm_provider="groq",
        groq_api_key="gsk_test_secret_12345",  # type: ignore[arg-type]
        groq_model="openai/gpt-oss-20b",
        groq_fallback_model="openai/gpt-oss-safeguard-20b",
    )
    provider = select_llm_provider(settings, transport=httpx.MockTransport(handler))
    assert isinstance(provider, FallbackLLMProvider)
    assert provider.available() is True

    caplog.set_level(logging.INFO)
    req = CompanyRequest(
        job_id=uuid4(),
        company_id=uuid4(),
        name="Acme",
        domain="acme.example.org",
        website="https://acme.example.org",
    )
    biz = asyncio.run(
        BusinessActivityInvestigator(llm=provider).investigate(
            req,
            WebsiteReport(access_status="ok"),
            LegalReport(overall_outcome=RegistryOutcome.UNSUPPORTED),
            ReputationReport(access_status="website_only"),
            [pub, priv],
        )
    )
    assert captured_models == ["openai/gpt-oss-20b"]
    assert "SECRET_CRM_BUDGET_90000" not in captured_bodies[0]
    assert "Primary Offering" in biz.offerings
    assert any(c.extraction_model == "groq:openai/gpt-oss-20b" for c in biz.claims)
    assert "gsk_test_secret_12345" not in caplog.text


def test_groq_fallback_on_429_and_timeout() -> None:
    pub, _ = _snippets()
    seen_models: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        import json

        model = json.loads(request.content.decode())["model"]
        seen_models.append(model)
        if model == "openai/gpt-oss-20b":
            if seen_models.count("openai/gpt-oss-20b") == 1:
                return httpx.Response(429, headers={"Retry-After": "0"})
            raise httpx.ReadTimeout("timed out")
        return _groq_json_response("Fallback Offering", str(pub.evidence_id))

    settings = Settings(
        llm_provider="groq",
        groq_api_key="gsk_test_secret_12345",  # type: ignore[arg-type]
        groq_model="openai/gpt-oss-20b",
        groq_fallback_model="openai/gpt-oss-safeguard-20b",
    )
    chain = FallbackLLMProvider(
        settings,
        groq_transport=httpx.MockTransport(handler),
        retry_backoff_seconds=0.0,
    )
    result = asyncio.run(chain.extract_from_snippets([pub], SAMPLE_SCHEMA))
    assert seen_models == [
        "openai/gpt-oss-20b",
        "openai/gpt-oss-20b",
        "openai/gpt-oss-safeguard-20b",
    ]
    assert result["offerings"] == ["Fallback Offering"]
    assert chain.last_used_name == "groq:openai/gpt-oss-safeguard-20b"


def test_groq_both_fail_falls_back_to_ollama() -> None:
    pub, _ = _snippets()
    groq_calls: list[str] = []
    ollama_calls: list[str] = []

    async def groq_handler(request: httpx.Request) -> httpx.Response:
        import json

        groq_calls.append(json.loads(request.content.decode())["model"])
        return httpx.Response(503)

    async def ollama_handler(request: httpx.Request) -> httpx.Response:
        import json

        ollama_calls.append(json.loads(request.content.decode())["model"])
        return httpx.Response(
            200,
            json={"message": {"content": '{"offerings": ["Local Ollama"], "claims": []}'}},
        )

    settings = Settings(
        llm_provider="groq",
        groq_api_key="gsk_test_secret_12345",  # type: ignore[arg-type]
        groq_model="openai/gpt-oss-20b",
        groq_fallback_model="openai/gpt-oss-safeguard-20b",
        ollama_model="qwen2.5:7b",
    )
    chain = FallbackLLMProvider(
        settings,
        groq_transport=httpx.MockTransport(groq_handler),
        ollama_transport=httpx.MockTransport(ollama_handler),
        retry_backoff_seconds=0.0,
    )
    result = asyncio.run(chain.extract_from_snippets([pub], SAMPLE_SCHEMA))
    assert groq_calls == [
        "openai/gpt-oss-20b",
        "openai/gpt-oss-20b",
        "openai/gpt-oss-safeguard-20b",
        "openai/gpt-oss-safeguard-20b",
    ]
    assert ollama_calls == ["qwen2.5:7b"]
    assert result["offerings"] == ["Local Ollama"]
    assert chain.last_used_name == "ollama:qwen2.5:7b"


def test_groq_auth_failure_does_not_retry_and_masks_secret(
    caplog: pytest.LogCaptureFixture,
) -> None:
    pub, _ = _snippets()
    calls: list[str] = []

    async def groq_handler(request: httpx.Request) -> httpx.Response:
        import json

        calls.append(json.loads(request.content.decode())["model"])
        return httpx.Response(401, json={"error": "invalid_api_key"})

    async def ollama_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    settings = Settings(
        llm_provider="groq",
        groq_api_key="gsk_super_secret_should_never_log",  # type: ignore[arg-type]
        groq_model="openai/gpt-oss-20b",
        groq_fallback_model="openai/gpt-oss-safeguard-20b",
        ollama_model="qwen2.5:7b",
    )
    caplog.set_level(logging.WARNING)
    chain = FallbackLLMProvider(
        settings,
        groq_transport=httpx.MockTransport(groq_handler),
        ollama_transport=httpx.MockTransport(ollama_handler),
        retry_backoff_seconds=0.0,
    )
    result = asyncio.run(chain.extract_from_snippets([pub], SAMPLE_SCHEMA))
    assert calls == ["openai/gpt-oss-20b"]
    assert result == {}
    assert chain.last_used_name == "disabled"
    assert "gsk_super_secret_should_never_log" not in caplog.text


def test_all_providers_disabled_or_malformed_fail_gracefully() -> None:
    pub, _ = _snippets()

    async def bad_json_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "not-json"}}]}
        )

    groq = GroqProvider(
        Settings(
            llm_provider="groq",
            groq_api_key="gsk_test",  # type: ignore[arg-type]
            groq_model="openai/gpt-oss-20b",
        ),
        transport=httpx.MockTransport(bad_json_handler),
        retry_backoff_seconds=0.0,
    )
    assert asyncio.run(groq.extract_from_snippets([pub], SAMPLE_SCHEMA)) == {}

    disabled = select_llm_provider(Settings(llm_provider="disabled"))
    assert isinstance(disabled, DisabledLLMProvider)
    assert asyncio.run(disabled.extract_from_snippets([pub], SAMPLE_SCHEMA)) == {}


def test_cors_configuration_and_rate_limiting() -> None:
    assert parse_allowed_origins(" http://127.0.0.1:5173, *, https://app.example.com/ ") == [
        "http://127.0.0.1:5173",
        "https://app.example.com",
    ]
    test_app = build_app(
        Settings(
            allowed_origins="http://127.0.0.1:5173",
            api_rate_limit_per_minute=2,
        )
    )

    @asynccontextmanager
    async def noop_lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.rate_limiter = RateLimiter(2)
        yield

    test_app.router.lifespan_context = noop_lifespan

    with TestClient(test_app) as client:
        allowed = client.options(
            "/api/v1/leads",
            headers={
                "Origin": "http://127.0.0.1:5173",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert allowed.headers.get("access-control-allow-origin") == "http://127.0.0.1:5173"

        blocked = client.options(
            "/api/v1/leads",
            headers={
                "Origin": "https://evil.example.net",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert "access-control-allow-origin" not in blocked.headers

        r1 = client.post("/api/v1/leads", json={})
        r2 = client.post("/api/v1/leads", json={})
        r3 = client.post("/api/v1/leads", json={})
        assert r1.status_code == 401
        assert r2.status_code == 401
        assert r3.status_code == 429
        assert "retry-after" in r3.headers


def test_xml_entity_and_oversized_response_rejected() -> None:
    async def noop_throttle(host: str, delay: float) -> None:
        return None

    async def resolver(host: str) -> list[str]:
        return ["93.184.216.34"]

    async def xxe_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        if request.url.path == "/sitemap.xml":
            return httpx.Response(
                200,
                headers={"content-type": "application/xml"},
                text='<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><urlset><url><loc>https://example.org/&xxe;</loc></url></urlset>',
            )
        return httpx.Response(
            200,
            headers={
                "content-type": "text/html",
                "content-length": str(MAX_BYTES + 100),
            },
            text="too large",
        )

    net = PublicHTTP(
        noop_throttle,
        timeout=5,
        resolver=resolver,
        transport=httpx.MockTransport(xxe_handler),
    )

    async def run() -> None:
        inv = WebsiteInvestigator(net)
        rep = WebsiteReport(access_status="ok")
        await inv._check_sitemap("https://example.org/", rep)
        assert rep.sitemap_urls == []

        with pytest.raises(Failure) as exc:
            await net.get("https://example.org/big", {"text/html"})
        assert exc.value.outcome == Outcome.BLOCKED

    asyncio.run(run())
