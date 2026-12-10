import asyncio
import time
from dataclasses import dataclass
from uuid import UUID

import httpx
from pydantic import HttpUrl
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.agents.legal import LegalInvestigator
from app.agents.website import TLSCertInfo, WebsiteInvestigator
from app.intake import LeadInput, ingest
from app.providers.network import PublicHTTP
from app.providers.registry.providers import (
    CompaniesHouseProvider,
    FcaWarningProvider,
    GleifProvider,
    RegistryRouter,
    SecEdgarProvider,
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


@dataclass
class SampleCase:
    key: str
    name: str
    website: str
    country: str
    reg_num: str | None
    inquiry: str | None
    expected_status: str
    expected_routing: str
    expect_escalation: bool


SAMPLES = [
    SampleCase(
        key="bm-uk-priority",
        name="Benchmark UK SaaS Ltd",
        website="https://bm-uk.example.org",
        country="GB",
        reg_num="10000001",
        inquiry="Need dedicated developers and cloud DevOps.",
        expected_status="COMPLETED",
        expected_routing="priority_lead",
        expect_escalation=False,
    ),
    SampleCase(
        key="bm-us-sec",
        name="Benchmark US Corp",
        website="https://bm-us.example.org",
        country="US",
        reg_num="0000320193",
        inquiry="Looking for data engineering.",
        expected_status="COMPLETED",
        expected_routing="priority_lead",
        expect_escalation=False,
    ),
    SampleCase(
        key="bm-uk-ambig",
        name="Northstar Benchmark",
        website="https://bm-ambig.example.org",
        country="GB",
        reg_num=None,
        inquiry=None,
        expected_status="NEEDS_REVIEW",
        expected_routing="review",
        expect_escalation=False,
    ),
    SampleCase(
        key="bm-uk-dissolved",
        name="Dissolved Benchmark Ltd",
        website="https://bm-dissolved.example.org",
        country="GB",
        reg_num="10000002",
        inquiry=None,
        expected_status="COMPLETED",
        expected_routing="review",
        expect_escalation=False,
    ),
    SampleCase(
        key="bm-uk-warned",
        name="Warned Capital Ltd",
        website="https://bm-warned.example.org",
        country="GB",
        reg_num="10000003",
        inquiry=None,
        expected_status="NEEDS_REVIEW",
        expected_routing="escalation",
        expect_escalation=True,
    ),
    SampleCase(
        key="bm-web-down",
        name="Offline Startup GmbH",
        website="https://bm-down.example.org",
        country="DE",
        reg_num=None,
        inquiry=None,
        expected_status="PARTIAL",
        expected_routing="review",
        expect_escalation=False,
    ),
]


def test_labeled_benchmark_and_throughput(isolated: None) -> None:
    async def run() -> None:
        settings = Settings(companies_house_api_key="test-key")  # type: ignore[arg-type]
        engine = create_async_engine(settings.database_url)
        try:
            def web_handler(request: httpx.Request) -> httpx.Response:
                host = request.headers.get("host", "")
                if host == "rdap.org":
                    return httpx.Response(404)
                if host == "bm-down.example.org":
                    return httpx.Response(503)
                if request.url.path == "/robots.txt":
                    return httpx.Response(200, text="User-agent: *\nAllow: /\n")
                if request.url.path == "/":
                    return httpx.Response(
                        200,
                        headers={"content-type": "text/html"},
                        text=(
                            "<html><title>Benchmark Company</title>"
                            "<body>Enterprise B2B SaaS using Python, AWS, React, Kubernetes. "
                            "We are hiring engineers. "
                            "<a href='https://linkedin.com/company/bench'>LinkedIn</a></body></html>"
                        ),
                    )
                return httpx.Response(404)

            def ch_handler(request: httpx.Request) -> httpx.Response:
                path = request.url.path
                if path == "/company/10000001":
                    return httpx.Response(
                        200,
                        json={
                            "company_number": "10000001",
                            "company_name": "BENCHMARK UK SAAS LTD",
                            "company_status": "active",
                        },
                    )
                if path == "/company/10000002":
                    return httpx.Response(
                        200,
                        json={
                            "company_number": "10000002",
                            "company_name": "DISSOLVED BENCHMARK LTD",
                            "company_status": "dissolved",
                        },
                    )
                if path == "/company/10000003":
                    return httpx.Response(
                        200,
                        json={
                            "company_number": "10000003",
                            "company_name": "WARNED CAPITAL LTD",
                            "company_status": "active",
                        },
                    )
                if path == "/search/companies":
                    return httpx.Response(
                        200,
                        json={
                            "items": [
                                {"company_number": "20000001"},
                                {"company_number": "20000002"},
                            ]
                        },
                    )
                if path == "/company/20000001":
                    return httpx.Response(
                        200,
                        json={
                            "company_number": "20000001",
                            "company_name": "NORTHSTAR BENCHMARK LTD",
                            "company_status": "active",
                        },
                    )
                if path == "/company/20000002":
                    return httpx.Response(
                        200,
                        json={
                            "company_number": "20000002",
                            "company_name": "NORTHSTAR BENCHMARK LIMITED",
                            "company_status": "active",
                        },
                    )
                return httpx.Response(200, json={"items": []})

            def sec_handler(request: httpx.Request) -> httpx.Response:
                if request.url.path == "/submissions/CIK0000320193.json":
                    return httpx.Response(
                        200,
                        json={"name": "Benchmark US Corp", "formerNames": []},
                    )
                return httpx.Response(404)

            def fca_handler(request: httpx.Request) -> httpx.Response:
                q = str(request.url.params.get("search", ""))
                if "Warned Capital" in q:
                    return httpx.Response(
                        200,
                        headers={"content-type": "application/json"},
                        json={
                            "warnings": [
                                {
                                    "name": "Warned Capital Ltd",
                                    "title": "Unauthorised firm",
                                    "url": "https://www.fca.org.uk/warning",
                                }
                            ]
                        },
                    )
                return httpx.Response(
                    200,
                    headers={"content-type": "application/json"},
                    json={"warnings": []},
                )

            def gleif_empty(request: httpx.Request) -> httpx.Response:
                return httpx.Response(200, json={"data": []})

            net = PublicHTTP(
                noop_throttle,
                timeout=5,
                resolver=public_resolver,
                transport=httpx.MockTransport(web_handler),
            )
            router = RegistryRouter(
                settings,
                companies_house=CompaniesHouseProvider(
                    settings, transport=httpx.MockTransport(ch_handler)
                ),
                sec_edgar=SecEdgarProvider(
                    settings, transport=httpx.MockTransport(sec_handler)
                ),
                gleif=GleifProvider(settings, transport=httpx.MockTransport(gleif_empty)),
                fca=FcaWarningProvider(settings, transport=httpx.MockTransport(fca_handler)),
            )
            wf = ResearchWorkflow(
                engine,
                settings,
                website_agent=WebsiteInvestigator(net, tls_probe=ok_tls),
                legal_agent=LegalInvestigator(router),
            )

            started = time.perf_counter()
            job_ids: list[UUID] = []
            for sample in SAMPLES:
                async with engine.begin() as conn:
                    receipt = await ingest(
                        conn,
                        LeadInput(
                            company_name=sample.name,
                            website=HttpUrl(sample.website),
                            country=sample.country,
                            registration_number=sample.reg_num,
                            inquiry_summary=sample.inquiry,
                        ),
                        "benchmark",
                        sample.key,
                        None,
                    )
                job_ids.append(receipt.job_id)
                state = await wf.run(receipt.job_id)
                assert state["final_status"] == sample.expected_status

                async with engine.connect() as conn:
                    sc = (
                        (
                            await conn.execute(
                                text("SELECT routing FROM scorecards WHERE job_id=:j"),
                                {"j": receipt.job_id},
                            )
                        )
                        .mappings()
                        .one()
                    )
                    assert sc["routing"] == sample.expected_routing

                    # Citation validity: every claim_evidence reference exists in evidence
                    bad_cites = await conn.scalar(
                        text(
                            """SELECT count(*) FROM claim_evidence ce
                               JOIN claims c ON c.id = ce.claim_id
                               LEFT JOIN evidence e ON e.id = ce.evidence_id
                               WHERE c.job_id=:j AND e.id IS NULL"""
                        ),
                        {"j": receipt.job_id},
                    )
                    assert bad_cites == 0

                    escalated = await conn.scalar(
                        text(
                            "SELECT count(*) FROM risk_flags WHERE job_id=:j AND escalate = true"
                        ),
                        {"j": receipt.job_id},
                    )
                    assert bool(escalated) is sample.expect_escalation

            elapsed = time.perf_counter() - started
            assert len(job_ids) == len(SAMPLES)
            assert elapsed < 30.0
        finally:
            await engine.dispose()

    asyncio.run(run())
