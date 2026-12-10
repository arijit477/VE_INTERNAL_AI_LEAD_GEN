import asyncio
from datetime import UTC, datetime
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from pydantic import HttpUrl
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.access import provision
from app.agents.business import BusinessActivityReport, ExtractedClaim
from app.agents.legal import LegalInvestigator, LegalReport
from app.agents.opportunity import OpportunityReport, ServiceOpportunity
from app.agents.reputation import ReputationReport
from app.agents.risk import RiskFlag, RiskReport
from app.agents.website import TLSCertInfo, WebsiteInvestigator, WebsiteReport
from app.intake import LeadInput, ingest
from app.main import app
from app.providers.llm.providers import EvidenceSnippet
from app.providers.network import PublicHTTP
from app.providers.registry.contracts import RegistryCandidate, RegistryOutcome
from app.providers.registry.providers import (
    CompaniesHouseProvider,
    FcaWarningProvider,
    GleifProvider,
    RegistryRouter,
)
from app.services.reports import build_report, render_markdown, render_pdf
from app.services.scoring import compute_scorecard
from app.settings import Settings
from app.workflows.graph import ResearchWorkflow

IP = "93.184.216.34"


async def noop_throttle(host: str, delay: float) -> None:
    return None


async def public_resolver(host: str) -> list[str]:
    return [IP]


async def ok_tls(host: str, ip: str, timeout: int = 5) -> TLSCertInfo:
    return TLSCertInfo(valid=True)


def test_scoring_thresholds_and_unknown_coverage() -> None:
    # 1. Zero coverage -> null scores, never implicitly zero
    sc_empty = compute_scorecard(
        WebsiteReport(access_status="unavailable"),
        LegalReport(overall_outcome=RegistryOutcome.UNAVAILABLE),
        ReputationReport(access_status="unavailable"),
        BusinessActivityReport(),
        RiskReport(),
        OpportunityReport(),
    )
    assert sc_empty.coverage_ratio == 0.0
    assert sc_empty.verification_score is None
    assert sc_empty.risk_score is None
    assert sc_empty.opportunity_score is None
    assert sc_empty.routing == "review"

    # 2. High verification, low risk, high opportunity -> priority_lead
    ev_id = uuid4()
    sc_priority = compute_scorecard(
        WebsiteReport(website="https://acme.example.org", access_status="ok"),
        LegalReport(
            overall_outcome=RegistryOutcome.FOUND,
            match_confidence=0.95,
            primary_record=RegistryCandidate(
                provider="companies_house",
                registration_number="12345678",
                legal_name="Acme Ltd",
                source_url="https://find-and-update.company-information.service.gov.uk/company/12345678",
                retrieved_at=datetime.now(UTC),
            ),
        ),
        ReputationReport(access_status="ok"),
        BusinessActivityReport(
            industries=["Software & SaaS"],
            business_model="B2B",
            technology_signals=["python", "aws", "react", "kubernetes"],
            hiring_evidence=True,
            claims=[
                ExtractedClaim(
                    subject_entity="Acme Ltd",
                    field="legal_name",
                    normalized_value="Acme Ltd",
                    status="verified",
                    supporting_evidence_ids=[ev_id],
                    rationale="Verified",
                )
            ],
        ),
        RiskReport(),
        OpportunityReport(
            opportunities=[
                ServiceOpportunity(
                    service_slug="dedicated-developers",
                    service_name="Dedicated Developers",
                    priority="high",
                    is_explicit_need=True,
                    rationale="Explicit need",
                    evidence_ids=[ev_id],
                ),
                ServiceOpportunity(
                    service_slug="cloud-devops",
                    service_name="Cloud & DevOps",
                    priority="medium",
                    is_explicit_need=False,
                    rationale="Hypothesis",
                    evidence_ids=[ev_id],
                ),
            ]
        ),
    )
    assert sc_priority.verification_score is not None and sc_priority.verification_score >= 80
    assert sc_priority.risk_score == 0.0
    assert sc_priority.opportunity_score is not None and sc_priority.opportunity_score >= 80
    assert sc_priority.routing == "priority_lead"

    # 3. Critical warning -> escalation
    sc_esc = compute_scorecard(
        WebsiteReport(website="https://acme.example.org", access_status="ok"),
        LegalReport(overall_outcome=RegistryOutcome.FOUND, match_confidence=0.9),
        ReputationReport(access_status="ok"),
        BusinessActivityReport(industries=["FinTech"]),
        RiskReport(
            requires_escalation=True,
            flags=[
                RiskFlag(
                    rule_id="RISK-REG-WARN-001",
                    severity="critical",
                    title="Official warning",
                    explanation="Matched FCA warning",
                    observed_at=datetime.now(UTC),
                    remediation="Escalate",
                    escalate=True,
                )
            ],
        ),
        OpportunityReport(),
    )
    assert sc_esc.risk_score is not None and sc_esc.risk_score >= 60
    assert sc_esc.routing == "escalation"


def test_report_citation_integrity_and_escaping() -> None:
    real_id = uuid4()
    fake_id = uuid4()
    snippets = [
        EvidenceSnippet(
            evidence_id=real_id,
            source_type="website_home",
            url="https://acme.example.org",
            title="Home",
            excerpt="Python SaaS",
        )
    ]
    biz = BusinessActivityReport(
        industries=["Software & SaaS"],
        claims=[
            ExtractedClaim(
                subject_entity="Acme <script>alert(1)</script>",
                field="industry",
                normalized_value="SaaS <img src=x onerror=alert(1)>",
                status="self_reported",
                supporting_evidence_ids=[real_id, fake_id],
                rationale="Test",
            )
        ],
    )
    web = WebsiteReport(access_status="ok")
    legal = LegalReport(overall_outcome=RegistryOutcome.NOT_FOUND)
    rep = ReputationReport(access_status="website_only")
    risk = RiskReport()
    opp = OpportunityReport()
    sc = compute_scorecard(web, legal, rep, biz, risk, opp)

    doc = build_report(
        job_id=uuid4(),
        company_id=uuid4(),
        company_name="Acme <script>alert(1)</script>",
        web=web,
        legal=legal,
        rep=rep,
        biz=biz,
        risk=risk,
        opp=opp,
        scorecard=sc,
        snippets=snippets,
    )
    claim_cites = doc.business_model["claims"][0]["supporting_evidence_ids"]
    assert str(real_id) in claim_cites
    assert str(fake_id) not in claim_cites

    md = render_markdown(doc)
    assert "<script>" not in md
    assert "&lt;script&gt;" in md

    pdf_bytes = render_pdf(doc)
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 500


def test_report_versioning_and_export_endpoints(isolated: None) -> None:
    async def run_jobs() -> tuple[str, str]:
        settings = Settings(companies_house_api_key="test-key")  # type: ignore[arg-type]
        engine = create_async_engine(settings.database_url)
        try:
            async with engine.begin() as conn:
                lead1 = await ingest(
                    conn,
                    LeadInput(
                        company_name="Synthetic Report Corp",
                        website=HttpUrl("https://synth-rep.example.org"),
                        country="GB",
                        registration_number="00009999",
                        inquiry_summary="Need dedicated developers.",
                    ),
                    "test",
                    "rep-1",
                    None,
                )
                lead2 = await ingest(
                    conn,
                    LeadInput(
                        company_name="Synthetic Report Corp",
                        website=HttpUrl("https://synth-rep.example.org"),
                        country="GB",
                        registration_number="00009999",
                        inquiry_summary="Need AI chatbot.",
                    ),
                    "test",
                    "rep-2",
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
                        text="<html><title>Synthetic Report Corp</title><body>Python AWS B2B SaaS</body></html>",
                    )
                return httpx.Response(404)

            def ch_handler(request: httpx.Request) -> httpx.Response:
                if request.url.path == "/company/00009999":
                    return httpx.Response(
                        200,
                        json={
                            "company_number": "00009999",
                            "company_name": "SYNTHETIC REPORT CORP",
                            "company_status": "active",
                        },
                    )
                return httpx.Response(200, json={"items": []})

            def empty_json(request: httpx.Request) -> httpx.Response:
                return httpx.Response(200, json={"data": [], "warnings": []})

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
                gleif=GleifProvider(settings, transport=httpx.MockTransport(empty_json)),
                fca=FcaWarningProvider(
                    settings, transport=httpx.MockTransport(empty_json)
                ),
            )
            wf = ResearchWorkflow(
                engine,
                settings,
                website_agent=WebsiteInvestigator(net, tls_probe=ok_tls),
                legal_agent=LegalInvestigator(router),
            )
            await wf.run(lead1.job_id)
            await wf.run(lead2.job_id)

            async with engine.connect() as conn:
                versions = (
                    await conn.scalars(
                        text(
                            "SELECT version FROM reports WHERE company_id=:c ORDER BY version"
                        ),
                        {"c": lead1.company_id},
                    )
                ).all()
            assert list(versions) == [1, 2]
            return str(lead1.company_id), str(lead2.job_id)
        finally:
            await engine.dispose()

    company_id, _ = asyncio.run(run_jobs())
    token = asyncio.run(provision("phase7-reader", "read-only"))
    headers = {"Authorization": f"Bearer {token}"}

    with TestClient(app) as client:
        companies = client.get("/api/v1/companies", headers=headers)
        assert companies.status_code == 200
        assert any(c["id"] == company_id for c in companies.json())

        comp_detail = client.get(f"/api/v1/companies/{company_id}", headers=headers)
        assert comp_detail.status_code == 200
        assert comp_detail.json()["latest_report"]["version"] == 2

        comp_rep = client.get(f"/api/v1/companies/{company_id}/report", headers=headers)
        assert comp_rep.status_code == 200
        report_id = comp_rep.json()["id"]

        rep_json = client.get(f"/api/v1/reports/{report_id}", headers=headers)
        assert rep_json.status_code == 200
        assert rep_json.json()["version"] == 2

        rep_md = client.get(f"/api/v1/reports/{report_id}/markdown", headers=headers)
        assert rep_md.status_code == 200
        assert "VE Intelligence Report" in rep_md.text

        rep_pdf = client.get(f"/api/v1/reports/{report_id}/pdf", headers=headers)
        assert rep_pdf.status_code == 200
        assert rep_pdf.headers["content-type"] == "application/pdf"
        assert rep_pdf.content.startswith(b"%PDF-")
