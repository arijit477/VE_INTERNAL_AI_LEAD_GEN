import asyncio
import hashlib
import hmac
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.access import provision
from app.intake import LeadInput, suffixes
from app.main import app

ROOT = Path(__file__).resolve().parents[1]


def test_validation() -> None:
    assert (
        suffixes("www.team.example.co.uk").top_domain_under_public_suffix
        == "example.co.uk"
    )
    assert suffixes("one.github.io").top_domain_under_public_suffix == "one.github.io"
    for bad in ["http://localhost", "http://127.0.0.1", "https://user@example.com"]:
        with pytest.raises(ValidationError):
            LeadInput(company_name="Test", website=bad)  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        LeadInput(company_name="   ")
    assert (
        LeadInput(company_name="Demo", business_email="demo@gmail.com").country is None
    )


def auth(role: str) -> dict[str, str]:
    token = asyncio.run(provision(role, role))
    return {"Authorization": "Bearer " + token}


def test_manual_and_crm(isolated: None) -> None:
    sales, reader = auth("sales"), auth("read-only")
    payload = {
        "company_name": "Synthetic Co",
        "website": "https://www.example.org",
        "country": "gb",
    }
    with TestClient(app) as client:
        assert client.get("/api/v1/leads").status_code == 401
        assert (
            client.post("/api/v1/leads", json=payload, headers=reader).status_code
            == 403
        )
        headers = {**sales, "Idempotency-Key": "repeat"}

        def submit(_: int) -> dict[str, str]:
            response = client.post("/api/v1/leads", json=payload, headers=headers)
            assert response.status_code == 202
            return dict(response.json())

        with ThreadPoolExecutor(4) as pool:
            receipts = list(pool.map(submit, range(4)))
        assert all(r == receipts[0] for r in receipts)
        assert (
            client.post(
                "/api/v1/leads", json={**payload, "country": "us"}, headers=headers
            ).status_code
            == 409
        )
        lead = client.get(
            "/api/v1/leads/" + receipts[0]["lead_id"], headers=reader
        ).json()
        assert lead["country"] == "GB" and lead["status"] == "QUEUED"
        job = client.get(
            "/api/v1/research/" + receipts[0]["job_id"], headers=reader
        ).json()
        assert [e["kind"] for e in job["events"]] == ["RECEIVED", "QUEUED"]
        body = json.dumps({**payload, "crm_external_id": "sandbox-101"}).encode()

        def signed(event: str, ts: int) -> dict[str, str]:
            digest = hmac.new(
                os.environ["CRM_WEBHOOK_SECRET"].encode(),
                f"{ts}.{event}.".encode() + body,
                hashlib.sha256,
            ).hexdigest()
            return {
                "X-CRM-Timestamp": str(ts),
                "X-CRM-Event-ID": event,
                "X-CRM-Signature": digest,
            }

        now = int(time.time())
        event = str(uuid4())
        crm = "/api/v1/webhooks/crm"
        assert (
            client.post(crm, content=body, headers=signed(event, now - 310)).status_code
            == 401
        )
        assert (
            client.post(
                crm, content=body + b" ", headers=signed(event, now)
            ).status_code
            == 401
        )
        first = client.post(crm, content=body, headers=signed(event, now))
        assert first.status_code == 202
        assert (
            client.post(crm, content=body, headers=signed(event, now)).status_code
            == 409
        )
        again = client.post(crm, content=body, headers=signed(str(uuid4()), now))
        assert again.status_code == 202 and again.json() == first.json()
        assert first.json()["company_id"] == receipts[0]["company_id"]
        other = client.post(
            "/api/v1/leads", json={**payload, "country": "ca"}, headers=sales
        )
        assert other.json()["company_id"] != first.json()["company_id"]
        assert len(client.get("/api/v1/leads", headers=reader).json()) == 3


def test_durable_dispatch(isolated: None) -> None:
    sales = auth("sales")
    with TestClient(app) as client:
        result = client.post(
            "/api/v1/leads", json={"company_name": "Synthetic delivery"}, headers=sales
        )
        assert result.status_code == 202
        job_id = result.json()["job_id"]
    # API has stopped. Publish through Redis before any worker is online.
    once = """import asyncio
from app.delivery import dispatch_one, settings
from sqlalchemy.ext.asyncio import create_async_engine
async def run():
    engine = create_async_engine(settings.database_url)
    assert await dispatch_one(engine)
    await engine.dispose()
asyncio.run(run())
"""
    subprocess.run([sys.executable, "-c", once], cwd=ROOT, check=True)
    # Simulate the duplicate publication possible after a publisher crash.
    duplicate = "from app.delivery import accept_research; import sys; accept_research.delay(sys.argv[1])"
    subprocess.run([sys.executable, "-c", duplicate, job_id], cwd=ROOT, check=True)
    with ExitStack() as stack, TestClient(app) as client:
        worker = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "celery",
                "-A",
                "app.delivery:celery",
                "worker",
                "--pool=solo",
                "--concurrency=1",
                "--without-gossip",
                "--without-mingle",
                "--hostname",
                os.environ["TASK_QUEUE"] + "@localhost",
            ],
            cwd=ROOT,
            stdout=subprocess.DEVNULL,
        )
        stack.callback(worker.wait, 20)
        stack.callback(worker.terminate)
        # A second job acts as a FIFO barrier after both deliveries of the first.
        second = client.post(
            "/api/v1/leads", json={"company_name": "Synthetic barrier"}, headers=sales
        ).json()
        dispatcher = subprocess.Popen([sys.executable, "-m", "app.delivery"], cwd=ROOT)
        stack.callback(dispatcher.wait, 20)
        stack.callback(dispatcher.terminate)
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            barrier = client.get(
                "/api/v1/research/" + second["job_id"], headers=sales
            ).json()
            if barrier["accepted_at"]:
                break
            assert worker.poll() is None and dispatcher.poll() is None
            time.sleep(0.2)
        assert barrier["accepted_at"]
        job = client.get("/api/v1/research/" + job_id, headers=sales).json()
        assert job["accepted_at"]
        assert [e["kind"] for e in job["events"]].count("WORKER_ACCEPTED") == 1
