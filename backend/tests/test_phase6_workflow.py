import asyncio
from datetime import UTC, datetime

import httpx
from fastapi.testclient import TestClient
from pydantic import AnyUrl, HttpUrl
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.access import provision
from app.agents.legal import LegalInvestigator
from app.agents.reputation import ReputationInvestigator
from app.agents.website import TLSCertInfo, WebsiteInvestigator
from app.delivery import record_acceptance
from app.intake import LeadInput, ingest
from app.main import app
from app.providers.contracts import CompanyRequest, Outcome, Result, Source
from app.providers.network import PublicHTTP
from app.providers.registry.providers import (
    CompaniesHouseProvider,
    FcaWarningProvider,
    GleifProvider,
    RegistryRouter,
)
from app.settings import Settings
from app.workflows.graph import ResearchWorkflow

IP = "93.184.216.34"


async def noop_throttle(host: str, delay: float) -> None:
    return None


async def public_resolver(host: str) -> list[str]:
    return [IP]


async def ok_tls(host: str, ip: str, timeout: int = 5) -> TLSCertInfo:
    return TLSCertInfo(valid=True)


def _fixture_router(settings: Settings) -> RegistryRouter:
    def empty(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [], "warnings": [], "items": []})

    return RegistryRouter(
        settings,
        companies_house=CompaniesHouseProvider(
            settings, transport=httpx.MockTransport(empty)
        ),
        gleif=GleifProvider(settings, transport=httpx.MockTransport(empty)),
        fca=FcaWarningProvider(settings, transport=httpx.MockTransport(empty)),
    )


def test_langgraph_workflow_fanout_supplemental_checkpoint_and_cache_reuse(
    isolated: None,
) -> None:
    async def run() -> None:
        settings = Settings()
        engine = create_async_engine(settings.database_url)
        try:
            async with engine.begin() as conn:
                first = await ingest(
                    conn,
                    LeadInput(
                        company_name="Synthetic Workflow Corp",
                        website=HttpUrl("https://synth-wf.example.org"),
                        country="DE",
                        inquiry_summary="Need dedicated developers.",
                    ),
                    "test",
                    "wf-first",
                    None,
                )

            def web_handler(request: httpx.Request) -> httpx.Response:
                if request.headers.get("host") == "rdap.org":
                    return httpx.Response(404)
                if request.url.path == "/robots.txt":
                    return httpx.Response(200, text="User-agent: *\nAllow: /\n")
                if request.url.path == "/":
                    return httpx.Response(
                        200,
                        headers={"content-type": "text/html"},
                        text="<html><title>Synthetic Workflow</title><body>Python AWS SaaS</body></html>",
                    )
                return httpx.Response(404)

            supplemental_calls = 0

            async def supp_search(req: CompanyRequest) -> Result:
                nonlocal supplemental_calls
                supplemental_calls += 1
                return Result(
                    outcome=Outcome.OK,
                    sources=[
                        Source(
                            url=AnyUrl("https://news.example.org/synth-wf"),
                            final_url=AnyUrl("https://news.example.org/synth-wf"),
                            title="Synthetic Workflow Corp expands",
                            excerpt="Synthetic Workflow Corp launched new cloud tooling.",
                            retrieved_at=datetime.now(UTC),
                        )
                    ],
                )

            net = PublicHTTP(
                noop_throttle,
                timeout=5,
                resolver=public_resolver,
                transport=httpx.MockTransport(web_handler),
            )
            wf = ResearchWorkflow(
                engine,
                settings,
                website_agent=WebsiteInvestigator(net, tls_probe=ok_tls),
                legal_agent=LegalInvestigator(_fixture_router(settings)),
                reputation_agent=ReputationInvestigator(),
                supplemental_search_fn=supp_search,
            )
            state1 = await wf.run(first.job_id)
            assert state1["final_status"] == "COMPLETED"
            assert supplemental_calls == 1
            assert state1["supplemental_passes"] == 1

            async with engine.connect() as conn:
                ckpt_count = await conn.scalar(
                    text("SELECT count(*) FROM workflow_checkpoints WHERE thread_id=:t"),
                    {"t": str(first.job_id)},
                )
            assert ckpt_count is not None and ckpt_count >= 1

            # Second lead for the same company must reuse fresh evidence without re-crawling
            async with engine.begin() as conn:
                second = await ingest(
                    conn,
                    LeadInput(
                        company_name="Synthetic Workflow Corp",
                        website=HttpUrl("https://synth-wf.example.org"),
                        country="DE",
                        inquiry_summary="Looking for an AI chatbot and RAG automation.",
                    ),
                    "test",
                    "wf-second",
                    None,
                )

            def fail_if_called(request: httpx.Request) -> httpx.Response:
                raise AssertionError("Website crawler must not run on fresh cache reuse")

            net_fail = PublicHTTP(
                noop_throttle,
                timeout=5,
                resolver=public_resolver,
                transport=httpx.MockTransport(fail_if_called),
            )
            wf_cached = ResearchWorkflow(
                engine,
                settings,
                website_agent=WebsiteInvestigator(net_fail, tls_probe=ok_tls),
                legal_agent=LegalInvestigator(_fixture_router(settings)),
            )
            state2 = await wf_cached.run(second.job_id)
            assert state2["cache_fresh"] is True
            assert state2["final_status"] == "COMPLETED"

            async with engine.connect() as conn:
                reused = await conn.scalar(
                    text(
                        "SELECT count(*) FROM research_events WHERE job_id=:j AND kind='EVIDENCE_REUSED'"
                    ),
                    {"j": second.job_id},
                )
                opp_slugs = (
                    await conn.scalars(
                        text("SELECT service_slug FROM opportunities WHERE job_id=:j"),
                        {"j": second.job_id},
                    )
                ).all()
            assert reused == 1
            assert "ai-agents-chatbots" in opp_slugs
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_partial_failure_and_worker_acceptance_dedup(isolated: None) -> None:
    async def run() -> None:
        settings = Settings()
        engine = create_async_engine(settings.database_url)
        try:
            async with engine.begin() as conn:
                receipt = await ingest(
                    conn,
                    LeadInput(
                        company_name="Synthetic Partial Corp",
                        website=HttpUrl("https://partial.example.org"),
                        country="DE",
                    ),
                    "test",
                    "wf-partial",
                    None,
                )

            # Worker acceptance deduplication
            assert await record_acceptance(receipt.job_id) is True
            assert await record_acceptance(receipt.job_id) is False

            def down_handler(request: httpx.Request) -> httpx.Response:
                return httpx.Response(503)

            net = PublicHTTP(
                noop_throttle,
                timeout=5,
                resolver=public_resolver,
                transport=httpx.MockTransport(down_handler),
            )
            wf = ResearchWorkflow(
                engine,
                settings,
                website_agent=WebsiteInvestigator(net, tls_probe=ok_tls),
                legal_agent=LegalInvestigator(_fixture_router(settings)),
            )
            state = await wf.run(receipt.job_id)
            assert state["final_status"] == "PARTIAL"
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_cancel_retry_and_sse_replay(isolated: None) -> None:
    token = asyncio.run(provision("phase6-analyst", "analyst"))

    headers = {"Authorization": f"Bearer {token}"}
    with TestClient(app) as client:
        submit = client.post(
            "/api/v1/leads",
            json={"company_name": "Synthetic SSE Corp", "country": "DE"},
            headers=headers,
        )
        assert submit.status_code == 202
        job_id = submit.json()["job_id"]

        # Cancel active job
        cancel_resp = client.post(f"/api/v1/research/{job_id}/cancel", headers=headers)
        assert cancel_resp.status_code == 200
        assert cancel_resp.json()["status"] == "CANCELLED"

        # Invalid transition (cancel already-cancelled job -> 409)
        cancel_again = client.post(f"/api/v1/research/{job_id}/cancel", headers=headers)
        assert cancel_again.status_code == 409

        # Retry cancelled job -> 202 QUEUED
        retry_resp = client.post(f"/api/v1/research/{job_id}/retry", headers=headers)
        assert retry_resp.status_code == 202
        assert retry_resp.json()["status"] == "QUEUED"

        # SSE auth check
        unauth_sse = client.get(f"/api/v1/research/{job_id}/events?once=true")
        assert unauth_sse.status_code == 401

        # SSE full stream & Last-Event-ID replay
        sse_all = client.get(
            f"/api/v1/research/{job_id}/events?once=true", headers=headers
        )
        assert sse_all.status_code == 200
        lines = [line for line in sse_all.text.splitlines() if line.startswith("id: ")]
        assert len(lines) >= 3
        first_id = lines[0].split("id: ", 1)[1].strip()

        sse_replay = client.get(
            f"/api/v1/research/{job_id}/events?once=true",
            headers={**headers, "Last-Event-ID": first_id},
        )
        assert sse_replay.status_code == 200
        replay_ids = [
            line.split("id: ", 1)[1].strip()
            for line in sse_replay.text.splitlines()
            if line.startswith("id: ")
        ]
        assert first_id not in replay_ids
        assert len(replay_ids) == len(lines) - 1
