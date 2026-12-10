"""Generic signed CRM sandbox adapter and outbound callback outbox."""

import hashlib
import hmac
import json
import time
from urllib.parse import urlparse
from uuid import UUID, uuid4

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from app.settings import Settings


def sign_payload(secret: str, timestamp: str, event_id: str, body: bytes) -> str:
    signed = f"{timestamp}.{event_id}.".encode() + body
    return hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()


def is_allowed_callback_url(url: str, settings: Settings) -> bool:
    if not url.strip():
        return False
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False
    if settings.crm_sandbox_mode:
        allowed = {
            h.strip().lower()
            for h in settings.crm_callback_allowed_hosts.split(",")
            if h.strip()
        }
        return parsed.hostname.lower() in allowed
    return True


async def enqueue_crm_callback(
    conn: AsyncConnection,
    settings: Settings,
    job_id: UUID,
    report_id: UUID,
) -> UUID | None:
    row = (
        (
            await conn.execute(
                text(
                    """SELECT l.id AS lead_id, l.company_id, l.crm_external_id,
                              r.version AS report_version, r.payload->>'executive_summary' AS summary,
                              s.routing, s.verification_score, s.risk_score, s.opportunity_score
                       FROM research_jobs j
                       JOIN leads l ON l.id = j.lead_id
                       JOIN reports r ON r.id = :rid
                       JOIN scorecards s ON s.id = r.scorecard_id
                       WHERE j.id = :jid"""
                ),
                {"jid": job_id, "rid": report_id},
            )
        )
        .mappings()
        .first()
    )
    if not row:
        return None

    outbox_id = uuid4()
    timestamp = str(int(time.time()))
    payload_obj = {
        "event_id": str(outbox_id),
        "timestamp": timestamp,
        "job_id": str(job_id),
        "lead_id": str(row["lead_id"]),
        "company_id": str(row["company_id"]),
        "crm_external_id": row["crm_external_id"],
        "report_id": str(report_id),
        "report_version": row["report_version"],
        "routing": row["routing"],
        "verification_score": row["verification_score"],
        "risk_score": row["risk_score"],
        "opportunity_score": row["opportunity_score"],
        "summary": row["summary"],
    }
    body = json.dumps(payload_obj, sort_keys=True).encode("utf-8")
    secret = settings.crm_webhook_secret.get_secret_value() or "sandbox-unsigned"
    signature = sign_payload(secret, timestamp, str(outbox_id), body)

    has_url = bool(settings.crm_callback_url.strip())
    if not has_url:
        status = "sandbox_held"
    elif not is_allowed_callback_url(settings.crm_callback_url, settings):
        status = "blocked"
    else:
        status = "pending"

    inserted = await conn.scalar(
        text(
            """INSERT INTO crm_outbox (
                   id, job_id, lead_id, company_id, crm_external_id,
                   report_id, payload, signature, status
               ) VALUES (
                   :id, :jid, :lid, :cid, :ext,
                   :rid, CAST(:payload AS jsonb), :sig, :status
               )
               ON CONFLICT (job_id, report_id) DO NOTHING
               RETURNING id"""
        ),
        {
            "id": outbox_id,
            "jid": job_id,
            "lid": row["lead_id"],
            "cid": row["company_id"],
            "ext": row["crm_external_id"],
            "rid": report_id,
            "payload": body.decode("utf-8"),
            "sig": signature,
            "status": status,
        },
    )
    return UUID(str(inserted)) if inserted else None


async def dispatch_crm_outbox(
    engine: AsyncEngine,
    settings: Settings,
    transport: httpx.AsyncBaseTransport | None = None,
) -> int:
    """Deliver pending CRM sandbox callbacks to allowed endpoints only."""
    delivered = 0
    url = settings.crm_callback_url.strip()
    if not url:
        return 0
    if not is_allowed_callback_url(url, settings):
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    """UPDATE crm_outbox
                       SET status = 'blocked',
                           last_error = 'Sandbox mode blocks non-loopback CRM callback hosts'
                       WHERE status = 'pending'"""
                )
            )
        return 0

    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    """SELECT id, payload, signature
                       FROM crm_outbox
                       WHERE status = 'pending'
                       ORDER BY created_at
                       LIMIT 20"""
                )
            )
        ).mappings().all()

    async with httpx.AsyncClient(
        timeout=settings.provider_timeout_seconds, transport=transport
    ) as client:
        for row in rows:
            oid = row["id"]
            payload = dict(row["payload"])
            ts = str(payload.get("timestamp", int(time.time())))
            body = json.dumps(payload, sort_keys=True).encode("utf-8")
            try:
                resp = await client.post(
                    url,
                    content=body,
                    headers={
                        "Content-Type": "application/json",
                        "X-VE-Event-Id": str(oid),
                        "X-VE-Timestamp": ts,
                        "X-VE-Signature": str(row["signature"]),
                    },
                )
                resp.raise_for_status()
                async with engine.begin() as conn:
                    await conn.execute(
                        text(
                            """UPDATE crm_outbox
                               SET status = 'delivered', attempts = attempts + 1,
                                   delivered_at = now(), last_error = NULL
                               WHERE id = :id"""
                        ),
                        {"id": oid},
                    )
                delivered += 1
            except httpx.HTTPError as exc:
                async with engine.begin() as conn:
                    await conn.execute(
                        text(
                            """UPDATE crm_outbox
                               SET status = 'failed', attempts = attempts + 1,
                                   last_error = :err
                               WHERE id = :id"""
                        ),
                        {"id": oid, "err": str(exc)[:300]},
                    )
    return delivered
