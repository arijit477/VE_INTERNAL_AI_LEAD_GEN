import asyncio
import hashlib
import hmac
import json
import os
import time
from uuid import UUID, uuid4

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.access import provision
from app.agents.legal import LegalInvestigator
from app.agents.website import TLSCertInfo, WebsiteInvestigator
from app.integrations.crm.sandbox import (
    dispatch_crm_outbox,
    is_allowed_callback_url,
    sign_payload,
)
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


def _signed_headers(secret: str, event_id: str, body: bytes) -> dict[str, str]:
    ts = str(int(time.time()))
    sig = sign_payload(secret, ts, event_id, body)
    return {
        "Content-Type": "application/json",
        "X-CRM-Event-Id": event_id,
        "X-CRM-Timestamp": ts,
        "X-CRM-Signature": sig,
    }


def test_crm_sandbox_blocks_external_hosts() -> None:
    settings = Settings(
        crm_sandbox_mode=True,
        crm_callback_url="https://live-crm.example.com/webhook",
    )
    assert is_allowed_callback_url(settings.crm_callback_url, settings) is False
    assert is_allowed_callback_url("http://127.0.0.1:9999/hook", settings) is True


def test_phase9_e2e_crm_ingestion_to_report_cache_reuse_and_sandbox_callback(
    isolated: None,
) -> None:
    secret = os.environ["CRM_WEBHOOK_SECRET"]

    with TestClient(app) as client:
        # 1. Signed CRM webhook ingestion
        body1 = json.dumps(
            {
                "company_name": "Synthetic CRM E2E Ltd",
                "website": "https://synth-crm.example.org",
                "country": "DE",
                "crm_external_id": "crm-e2e-1",
                "inquiry_summary": "Need dedicated developers.",
            }
        ).encode()
        r1 = client.post(
            "/api/v1/webhooks/crm",
            content=body1,
            headers=_signed_headers(secret, str(uuid4()), body1),
        )
        assert r1.status_code == 202
        job1_id = UUID(r1.json()["job_id"])

        # 2. Second lead for same company
        body2 = json.dumps(
            {
                "company_name": "Synthetic CRM E2E Ltd",
                "website": "https://synth-crm.example.org",
                "country": "DE",
                "crm_external_id": "crm-e2e-2",
                "inquiry_summary": "Need AI chatbot.",
            }
        ).encode()
        r2 = client.post(
            "/api/v1/webhooks/crm",
            content=body2,
            headers=_signed_headers(secret, str(uuid4()), body2),
        )
        assert r2.status_code == 202
        job2_id = UUID(r2.json()["job_id"])

    async def run_workflows() -> None:
        settings = Settings(crm_callback_url="http://127.0.0.1:9999/sandbox-hook")
        engine = create_async_engine(settings.database_url)
        try:
            def web_handler(request: httpx.Request) -> httpx.Response:
                if request.headers.get("host") == "rdap.org":
                    return httpx.Response(404)
                if request.url.path == "/robots.txt":
                    return httpx.Response(200, text="User-agent: *\nAllow: /\n")
                if request.url.path == "/":
                    return httpx.Response(
                        200,
                        headers={"content-type": "text/html"},
                        text="<html><title>Synthetic CRM E2E</title><body>Python AWS SaaS</body></html>",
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
            st1 = await wf.run(job1_id)
            assert st1["final_status"] == "COMPLETED"

            # Second lead reuses fresh evidence
            st2 = await wf.run(job2_id)
            assert st2["cache_fresh"] is True
            assert st2["final_status"] == "COMPLETED"

            # Dispatch signed callbacks to loopback sandbox transport
            delivered_payloads: list[tuple[dict[str, str], bytes]] = []

            def sandbox_receiver(request: httpx.Request) -> httpx.Response:
                delivered_payloads.append(
                    (dict(request.headers), request.content)
                )
                return httpx.Response(200, json={"ok": True})

            count = await dispatch_crm_outbox(
                engine, settings, transport=httpx.MockTransport(sandbox_receiver)
            )
            assert count == 2
            assert len(delivered_payloads) == 2

            # Verify HMAC signature on delivered sandbox callback
            hdrs, raw_body = delivered_payloads[0]
            ev_id = hdrs["x-ve-event-id"]
            ts = hdrs["x-ve-timestamp"]
            sig = hdrs["x-ve-signature"]
            expected = hmac.new(
                secret.encode(), f"{ts}.{ev_id}.".encode() + raw_body, hashlib.sha256
            ).hexdigest()
            assert hmac.compare_digest(expected, sig)

            async with engine.connect() as conn:
                statuses = (
                    await conn.scalars(
                        text("SELECT status FROM crm_outbox ORDER BY created_at")
                    )
                ).all()
            assert list(statuses) == ["delivered", "delivered"]
        finally:
            await engine.dispose()

    asyncio.run(run_workflows())

    analyst_token = asyncio.run(provision("crm-analyst", "analyst"))
    reader_token = asyncio.run(provision("crm-reader", "read-only"))
    with TestClient(app) as client:
        assert (
            client.get(
                "/api/v1/crm/outbox",
                headers={"Authorization": f"Bearer {reader_token}"},
            ).status_code
            == 403
        )
        outbox_resp = client.get(
            "/api/v1/crm/outbox",
            headers={"Authorization": f"Bearer {analyst_token}"},
        )
        assert outbox_resp.status_code == 200
        assert len(outbox_resp.json()) == 2
