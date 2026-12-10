import asyncio

import httpx
from fastapi.testclient import TestClient
from pydantic import HttpUrl
from sqlalchemy.ext.asyncio import create_async_engine

from app.access import provision
from app.agents.legal import LegalInvestigator
from app.agents.website import TLSCertInfo, WebsiteInvestigator
from app.intake import LeadInput, ingest
from app.main import app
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


def test_phase8_dashboard_api_endpoints_and_rbac(isolated: None) -> None:
    async def setup_data() -> tuple[str, str]:
        settings = Settings()
        engine = create_async_engine(settings.database_url)
        try:
            async with engine.begin() as conn:
                receipt = await ingest(
                    conn,
                    LeadInput(
                        company_name="Synthetic UI Corp",
                        website=HttpUrl("https://synth-ui.example.org"),
                        country="DE",
                        inquiry_summary="Looking for dedicated developers.",
                    ),
                    "test",
                    "phase8-ui",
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
                        text="<html><title>Synthetic UI Corp</title><body>Python AWS B2B SaaS</body></html>",
                    )
                return httpx.Response(404)

            def empty_json(request: httpx.Request) -> httpx.Response:
                return httpx.Response(200, json={"data": [], "warnings": [], "items": []})

            net = PublicHTTP(
                noop_throttle,
                timeout=5,
                resolver=public_resolver,
                transport=httpx.MockTransport(web_handler),
            )
            router = RegistryRouter(
                settings,
                companies_house=CompaniesHouseProvider(
                    settings, transport=httpx.MockTransport(empty_json)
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
            await wf.run(receipt.job_id)
            return str(receipt.company_id), str(receipt.job_id)
        finally:
            await engine.dispose()

    company_id, _ = asyncio.run(setup_data())
    analyst_token = asyncio.run(provision("ui-analyst", "analyst"))
    reader_token = asyncio.run(provision("ui-reader", "read-only"))
    analyst_h = {"Authorization": f"Bearer {analyst_token}"}
    reader_h = {"Authorization": f"Bearer {reader_token}"}

    with TestClient(app) as client:
        me = client.get("/api/v1/auth/me", headers=analyst_h)
        assert me.status_code == 200
        assert me.json()["role"] == "analyst"

        overview = client.get("/api/v1/analytics/overview", headers=reader_h)
        assert overview.status_code == 200
        assert overview.json()["total_leads"] == 1

        intel = client.get(
            f"/api/v1/companies/{company_id}/intelligence", headers=reader_h
        )
        assert intel.status_code == 200
        assert intel.json()["company"]["name"] == "Synthetic UI Corp"
        assert intel.json()["latest_report"] is not None

        flags = client.get("/api/v1/risk/flags", headers=reader_h)
        assert flags.status_code == 200
        assert len(flags.json()) >= 1
        flag_id = flags.json()[0]["id"]

        # Read-only user cannot resolve risk flags
        deny = client.post(
            f"/api/v1/risk/flags/{flag_id}/resolve",
            json={"resolution_status": "resolved"},
            headers=reader_h,
        )
        assert deny.status_code == 403

        allow = client.post(
            f"/api/v1/risk/flags/{flag_id}/resolve",
            json={"resolution_status": "resolved"},
            headers=analyst_h,
        )
        assert allow.status_code == 200
        assert allow.json()["resolution_status"] == "resolved"

        assert client.get("/api/v1/opportunities", headers=reader_h).status_code == 200
        assert client.get("/api/v1/reports", headers=reader_h).status_code == 200
        assert client.get("/api/v1/admin/overview", headers=reader_h).status_code == 403
        admin_ok = client.get("/api/v1/admin/overview", headers=analyst_h)
        assert admin_ok.status_code == 200
        assert len(admin_ok.json()["service_catalogue"]) == 11
