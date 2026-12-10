import asyncio
import hashlib
import hmac
import json
import secrets
import time
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import text

<<<<<<< Updated upstream
from app.access import (
    Actor,
    authenticated,
    fingerprint,
    hash_password,
    verify_password,
)
=======
from app.access import Actor, authenticated, rate_limit
>>>>>>> Stashed changes
from app.intake import LeadInput, Receipt, ingest
from app.providers.store import usage
from app.services.reports import ReportDocument, render_pdf
from app.workflows.graph import InvalidTransitionError, transition_job

router = APIRouter(prefix="/api/v1")
User = Annotated[Actor, Depends(authenticated)]


@router.get("/providers/usage")
async def provider_usage(request: Request, user: User) -> list[dict[str, object]]:
    async with request.app.state.engine.connect() as conn:
        return await usage(conn, request.app.state.settings)


class LeadView(LeadInput):
    id: UUID
    company_id: UUID
    job_id: UUID
    source: str
    status: str
    created_at: datetime


class Event(BaseModel):
    id: int
    kind: str
    message: str
    created_at: datetime


class Job(BaseModel):
    id: UUID
    lead_id: UUID
    status: str
    accepted_at: datetime | None
    created_at: datetime
    events: list[Event]


LEAD_FIELDS = """SELECT l.id,l.company_id,l.company_name,l.country,l.website,l.business_email,
    l.registration_number,l.inquiry_summary,l.crm_external_id,l.received_at,l.created_at,l.source,
    j.id AS job_id,j.status FROM leads l JOIN research_jobs j ON j.lead_id=l.id"""


@router.post("/leads", status_code=202, dependencies=[Depends(rate_limit)])
async def submit(
    lead: LeadInput,
    request: Request,
    user: User,
    idempotency_key: Annotated[str | None, Header(min_length=1, max_length=128)] = None,
) -> Receipt:
    if user.role == "read-only":
        raise HTTPException(403, "Lead submission requires write access")
    async with request.app.state.engine.begin() as conn:
        return await ingest(
            conn, lead, f"manual/{user.id}", idempotency_key or str(uuid4()), user.id
        )


@router.get("/leads")
async def leads(
    request: Request,
    user: User,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
) -> list[LeadView]:
    async with request.app.state.engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    LEAD_FIELDS
                    + " ORDER BY l.created_at DESC,l.id DESC LIMIT :n OFFSET :o"
                ),
                {"n": limit, "o": offset},
            )
        ).mappings()
        return [LeadView.model_validate(row) for row in rows]


@router.get("/leads/{lead_id}")
async def detail(lead_id: UUID, request: Request, user: User) -> LeadView:
    async with request.app.state.engine.connect() as conn:
        row = (
            (await conn.execute(text(LEAD_FIELDS + " WHERE l.id=:id"), {"id": lead_id}))
            .mappings()
            .first()
        )
        if row is None:
            raise HTTPException(404, "Lead not found")
        return LeadView.model_validate(row)


@router.get("/research/{job_id}")
async def research(job_id: UUID, request: Request, user: User) -> Job:
    async with request.app.state.engine.connect() as conn:
        row = (
            (
                await conn.execute(
                    text("SELECT * FROM research_jobs WHERE id=:id"), {"id": job_id}
                )
            )
            .mappings()
            .first()
        )
        if not row:
            raise HTTPException(404, "Research job not found")
        events = (
            await conn.execute(
                text("SELECT * FROM research_events WHERE job_id=:id ORDER BY id"),
                {"id": job_id},
            )
        ).mappings()
        return Job(**row, events=[Event.model_validate(event) for event in events])


TERMINAL_STATUSES = frozenset(
    {"COMPLETED", "PARTIAL", "NEEDS_REVIEW", "FAILED", "CANCELLED"}
)


class JobActionResponse(BaseModel):
    job_id: UUID
    status: str


@router.post("/research/{job_id}/retry", status_code=202, dependencies=[Depends(rate_limit)])
async def retry_research(
    job_id: UUID, request: Request, user: User
) -> JobActionResponse:
    if user.role == "read-only":
        raise HTTPException(403, "Retrying research requires write access")
    async with request.app.state.engine.begin() as conn:
        retries = await conn.scalar(
            text("SELECT retry_count FROM research_jobs WHERE id=:id"), {"id": job_id}
        )
        if retries is None:
            raise HTTPException(404, "Research job not found")
        if int(retries) >= 3:
            raise HTTPException(409, "Maximum retry limit reached")
        try:
            new_status = await transition_job(
                conn,
                job_id,
                "QUEUED",
                "RETRIED",
                f"Research job queued for retry by {user.id}",
            )
        except InvalidTransitionError as exc:
            raise HTTPException(409, str(exc)) from exc
        await conn.execute(
            text(
                """INSERT INTO outbox_events (job_id, attempts, next_attempt_at, delivered_at)
                   VALUES (:id, 0, now(), NULL)
                   ON CONFLICT (job_id) DO UPDATE
                   SET attempts = 0, next_attempt_at = now(), delivered_at = NULL"""
            ),
            {"id": job_id},
        )
    return JobActionResponse(job_id=job_id, status=new_status)


@router.post("/research/{job_id}/cancel", dependencies=[Depends(rate_limit)])
async def cancel_research(
    job_id: UUID, request: Request, user: User
) -> JobActionResponse:
    if user.role == "read-only":
        raise HTTPException(403, "Cancelling research requires write access")
    async with request.app.state.engine.begin() as conn:
        try:
            new_status = await transition_job(
                conn,
                job_id,
                "CANCELLED",
                "CANCELLED",
                f"Research job cancelled by {user.id}",
            )
        except ValueError as exc:
            raise HTTPException(404, "Research job not found") from exc
        except InvalidTransitionError as exc:
            raise HTTPException(409, str(exc)) from exc
    return JobActionResponse(job_id=job_id, status=new_status)


@router.get("/research/{job_id}/events", dependencies=[Depends(rate_limit)])
async def research_events_sse(
    job_id: UUID,
    request: Request,
    user: User,
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
    once: bool = Query(False),
) -> StreamingResponse:
    cursor = int(last_event_id) if last_event_id and last_event_id.isdigit() else 0
    async with request.app.state.engine.connect() as conn:
        exists = await conn.scalar(
            text("SELECT id FROM research_jobs WHERE id=:id"), {"id": job_id}
        )
        if not exists:
            raise HTTPException(404, "Research job not found")

    async def stream() -> AsyncIterator[str]:
        nonlocal cursor
        for _ in range(120):
            async with request.app.state.engine.connect() as conn:
                rows = (
                    await conn.execute(
                        text(
                            """SELECT id, kind, message, created_at
                               FROM research_events
                               WHERE job_id = :id AND id > :cursor
                               ORDER BY id"""
                        ),
                        {"id": job_id, "cursor": cursor},
                    )
                ).mappings()
                for row in rows:
                    cursor = int(row["id"])
                    payload = json.dumps(
                        {
                            "id": cursor,
                            "kind": row["kind"],
                            "message": row["message"],
                            "created_at": row["created_at"].isoformat(),
                        }
                    )
                    yield f"id: {cursor}\nevent: {row['kind']}\ndata: {payload}\n\n"
                status = await conn.scalar(
                    text("SELECT status FROM research_jobs WHERE id=:id"),
                    {"id": job_id},
                )
            if once or str(status) in TERMINAL_STATUSES:
                break
            await asyncio.sleep(0.5)

    return StreamingResponse(stream(), media_type="text/event-stream")


class CompanySummary(BaseModel):
    id: UUID
    name: str
    domain: str | None
    country: str | None
    created_at: datetime
    latest_verification_score: float | None = None
    latest_risk_score: float | None = None
    latest_opportunity_score: float | None = None
    latest_routing: str | None = None


@router.get("/companies")
async def list_companies(
    request: Request,
    user: User,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
) -> list[CompanySummary]:
    async with request.app.state.engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    """SELECT c.id, c.name, c.domain, c.country, c.created_at,
                              s.verification_score AS latest_verification_score,
                              s.risk_score AS latest_risk_score,
                              s.opportunity_score AS latest_opportunity_score,
                              s.routing AS latest_routing
                       FROM companies c
                       LEFT JOIN LATERAL (
                           SELECT verification_score, risk_score, opportunity_score, routing
                           FROM scorecards
                           WHERE company_id = c.id
                           ORDER BY version DESC
                           LIMIT 1
                       ) s ON true
                       ORDER BY c.created_at DESC, c.id DESC
                       LIMIT :n OFFSET :o"""
                ),
                {"n": limit, "o": offset},
            )
        ).mappings()
        return [CompanySummary.model_validate(r) for r in rows]


@router.get("/companies/{company_id}")
async def get_company(
    company_id: UUID, request: Request, user: User
) -> dict[str, object]:
    async with request.app.state.engine.connect() as conn:
        comp = (
            (
                await conn.execute(
                    text("SELECT id, name, domain, country, created_at FROM companies WHERE id=:id"),
                    {"id": company_id},
                )
            )
            .mappings()
            .first()
        )
        if not comp:
            raise HTTPException(404, "Company not found")
        scorecard = (
            (
                await conn.execute(
                    text(
                        """SELECT id, version, scoring_version, verification_score, risk_score,
                                  opportunity_score, coverage_ratio, routing, rationale, created_at
                           FROM scorecards WHERE company_id=:id ORDER BY version DESC LIMIT 1"""
                    ),
                    {"id": company_id},
                )
            )
            .mappings()
            .first()
        )
        report = (
            (
                await conn.execute(
                    text(
                        """SELECT id, version, report_version, created_at
                           FROM reports WHERE company_id=:id ORDER BY version DESC LIMIT 1"""
                    ),
                    {"id": company_id},
                )
            )
            .mappings()
            .first()
        )
        return {
            "company": dict(comp),
            "latest_scorecard": dict(scorecard) if scorecard else None,
            "latest_report": dict(report) if report else None,
        }


@router.get("/companies/{company_id}/report")
async def get_company_latest_report(
    company_id: UUID, request: Request, user: User
) -> dict[str, object]:
    async with request.app.state.engine.connect() as conn:
        row = (
            (
                await conn.execute(
                    text(
                        """SELECT id, version, report_version, payload, created_at
                           FROM reports WHERE company_id=:id ORDER BY version DESC LIMIT 1"""
                    ),
                    {"id": company_id},
                )
            )
            .mappings()
            .first()
        )
        if not row:
            raise HTTPException(404, "Report not found for company")
        return dict(row)


@router.get("/reports/{report_id}")
async def get_report(
    report_id: UUID, request: Request, user: User
) -> dict[str, object]:
    async with request.app.state.engine.connect() as conn:
        row = (
            (
                await conn.execute(
                    text(
                        "SELECT id, job_id, company_id, version, report_version, payload, created_at FROM reports WHERE id=:id"
                    ),
                    {"id": report_id},
                )
            )
            .mappings()
            .first()
        )
        if not row:
            raise HTTPException(404, "Report not found")
        return dict(row)


@router.get("/reports/{report_id}/markdown")
async def get_report_markdown(
    report_id: UUID, request: Request, user: User
) -> Response:
    async with request.app.state.engine.connect() as conn:
        md = await conn.scalar(
            text("SELECT markdown FROM reports WHERE id=:id"), {"id": report_id}
        )
        if md is None:
            raise HTTPException(404, "Report not found")
        return Response(content=str(md), media_type="text/markdown; charset=utf-8")


@router.get("/reports/{report_id}/pdf")
async def get_report_pdf(
    report_id: UUID, request: Request, user: User
) -> Response:
    async with request.app.state.engine.connect() as conn:
        payload = await conn.scalar(
            text("SELECT payload FROM reports WHERE id=:id"), {"id": report_id}
        )
        if payload is None:
            raise HTTPException(404, "Report not found")
    doc = ReportDocument.model_validate(payload)
    pdf_bytes = render_pdf(doc)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="report-{report_id}.pdf"'},
    )


@router.get("/auth/me")
async def auth_me(user: User) -> Actor:
    return user


class AuthStatus(BaseModel):
    has_users: bool


class CredentialsInput(BaseModel):
    username: str = Field(min_length=2, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")
    password: str = Field(min_length=8, max_length=128)


class AuthSession(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: Actor


class CreateUserInput(CredentialsInput):
    role: str = Field(pattern=r"^(admin|analyst|sales|read-only)$")


@router.get("/auth/status")
async def auth_status(request: Request) -> AuthStatus:
    async with request.app.state.engine.connect() as conn:
        count = await conn.scalar(text("SELECT count(*) FROM users WHERE active"))
    return AuthStatus(has_users=bool(count and int(count) > 0))


@router.post("/auth/bootstrap", status_code=201)
async def auth_bootstrap(body: CredentialsInput, request: Request) -> AuthSession:
    token = secrets.token_urlsafe(32)
    pw_hash = hash_password(body.password)
    uid = uuid4()
    async with request.app.state.engine.begin() as conn:
        count = await conn.scalar(text("SELECT count(*) FROM users"))
        if count and int(count) > 0:
            raise HTTPException(
                403, "Workspace already initialized; sign in with an existing account"
            )
        await conn.execute(
            text(
                """INSERT INTO users (id, username, role, token_hash, password_hash, last_login_at)
                   VALUES (:id, :name, 'admin', :thash, :phash, now())"""
            ),
            {
                "id": uid,
                "name": body.username,
                "thash": fingerprint(token),
                "phash": pw_hash,
            },
        )
    return AuthSession(
        access_token=token,
        user=Actor(id=uid, username=body.username, role="admin"),
    )


@router.post("/auth/login")
async def auth_login(body: CredentialsInput, request: Request) -> AuthSession:
    async with request.app.state.engine.begin() as conn:
        row = (
            (
                await conn.execute(
                    text(
                        """SELECT id, username, role, password_hash, active
                           FROM users WHERE username = :name"""
                    ),
                    {"name": body.username},
                )
            )
            .mappings()
            .first()
        )
        if (
            not row
            or not row["active"]
            or not verify_password(body.password, row["password_hash"])
        ):
            raise HTTPException(401, "Invalid username or password")
        token = secrets.token_urlsafe(32)
        await conn.execute(
            text(
                """UPDATE users
                   SET token_hash = :thash, last_login_at = now()
                   WHERE id = :id"""
            ),
            {"id": row["id"], "thash": fingerprint(token)},
        )
    return AuthSession(
        access_token=token,
        user=Actor(id=row["id"], username=row["username"], role=row["role"]),
    )


@router.post("/auth/logout")
async def auth_logout(request: Request, user: User) -> dict[str, str]:
    revoked = fingerprint(secrets.token_urlsafe(32))
    async with request.app.state.engine.begin() as conn:
        await conn.execute(
            text("UPDATE users SET token_hash = :thash WHERE id = :id"),
            {"id": user.id, "thash": revoked},
        )
    return {"status": "signed_out"}


@router.post("/admin/users", status_code=201)
async def create_user_account(
    body: CreateUserInput, request: Request, user: User
) -> dict[str, object]:
    if user.role != "admin":
        raise HTTPException(403, "Only admins can create user accounts")
    token = secrets.token_urlsafe(32)
    pw_hash = hash_password(body.password)
    uid = uuid4()
    async with request.app.state.engine.begin() as conn:
        existing = await conn.scalar(
            text("SELECT id FROM users WHERE username = :name"),
            {"name": body.username},
        )
        if existing:
            raise HTTPException(409, "Username already exists")
        await conn.execute(
            text(
                """INSERT INTO users (id, username, role, token_hash, password_hash)
                   VALUES (:id, :name, :role, :thash, :phash)"""
            ),
            {
                "id": uid,
                "name": body.username,
                "role": body.role,
                "thash": fingerprint(token),
                "phash": pw_hash,
            },
        )
    return {"id": str(uid), "username": body.username, "role": body.role}


@router.get("/analytics/overview")
async def analytics_overview(request: Request, user: User) -> dict[str, object]:
    async with request.app.state.engine.connect() as conn:
        counts = (
            (
                await conn.execute(
                    text(
                        """SELECT
                               count(*) AS total_leads,
                               count(*) FILTER (WHERE j.status = 'COMPLETED') AS completed,
                               count(*) FILTER (WHERE j.status IN ('RECEIVED','QUEUED','RESOLVING','RESEARCHING','VERIFYING','SCORING','REPORTING')) AS pending,
                               count(*) FILTER (WHERE j.status = 'NEEDS_REVIEW') AS needs_review
                           FROM leads l
                           JOIN research_jobs j ON j.lead_id = l.id"""
                    )
                )
            )
            .mappings()
            .one()
        )
        high_opp = await conn.scalar(
            text("SELECT count(*) FROM scorecards WHERE opportunity_score >= 80")
        )
        recent = (
            await conn.execute(
                text(
                    """SELECT j.id AS job_id, l.id AS lead_id, l.company_id, l.company_name,
                              j.status, j.created_at
                       FROM research_jobs j
                       JOIN leads l ON l.id = j.lead_id
                       ORDER BY j.created_at DESC
                       LIMIT 10"""
                )
            )
        ).mappings()
        series = (
            await conn.execute(
                text(
                    """SELECT to_char(date_trunc('day', created_at AT TIME ZONE 'UTC'), 'YYYY-MM-DD') AS day,
                              count(*) AS leads
                       FROM leads
                       GROUP BY 1
                       ORDER BY 1 DESC
                       LIMIT 14"""
                )
            )
        ).mappings()
    return {
        "total_leads": int(counts["total_leads"]),
        "completed": int(counts["completed"]),
        "pending": int(counts["pending"]),
        "needs_review": int(counts["needs_review"]),
        "high_opportunity": int(high_opp or 0),
        "recent_jobs": [dict(r) for r in recent],
        "daily_series": list(reversed([dict(r) for r in series])),
    }


@router.get("/companies/{company_id}/intelligence")
async def company_intelligence(
    company_id: UUID, request: Request, user: User
) -> dict[str, object]:
    async with request.app.state.engine.connect() as conn:
        comp = (
            (
                await conn.execute(
                    text("SELECT id, name, domain, country, created_at FROM companies WHERE id=:id"),
                    {"id": company_id},
                )
            )
            .mappings()
            .first()
        )
        if not comp:
            raise HTTPException(404, "Company not found")
        evidence = (
            await conn.execute(
                text(
                    """SELECT id, job_id, provider, source_url, final_url, source_type,
                              title, retrieval_time, bounded_excerpt, quality, access_status, expiry
                       FROM evidence WHERE company_id=:id ORDER BY retrieval_time DESC LIMIT 50"""
                ),
                {"id": company_id},
            )
        ).mappings()
        registry = (
            await conn.execute(
                text(
                    """SELECT id, provider, country, outcome, registration_number, legal_name,
                              status, incorporation_date, registered_address, match_confidence,
                              source_url, retrieved_at
                       FROM registry_records WHERE company_id=:id ORDER BY retrieved_at DESC"""
                ),
                {"id": company_id},
            )
        ).mappings()
        claims = (
            await conn.execute(
                text(
                    """SELECT id, field, normalized_value, status, rationale, extraction_model, created_at
                       FROM claims WHERE company_id=:id ORDER BY created_at DESC LIMIT 50"""
                ),
                {"id": company_id},
            )
        ).mappings()
        flags = (
            await conn.execute(
                text(
                    """SELECT id, rule_id, rule_version, severity, title, explanation,
                              remediation, escalate, resolution_status, observed_at
                       FROM risk_flags WHERE company_id=:id ORDER BY observed_at DESC"""
                ),
                {"id": company_id},
            )
        ).mappings()
        opps = (
            await conn.execute(
                text(
                    """SELECT id, service_slug, service_name, priority, is_explicit_need,
                              rationale, discovery_questions, uncertainty, created_at
                       FROM opportunities WHERE company_id=:id ORDER BY created_at DESC"""
                ),
                {"id": company_id},
            )
        ).mappings()
        scorecard = (
            (
                await conn.execute(
                    text(
                        """SELECT id, version, scoring_version, verification_score, risk_score,
                                  opportunity_score, coverage_ratio, routing, rationale, created_at
                           FROM scorecards WHERE company_id=:id ORDER BY version DESC LIMIT 1"""
                    ),
                    {"id": company_id},
                )
            )
            .mappings()
            .first()
        )
        report = (
            (
                await conn.execute(
                    text(
                        "SELECT id, version, report_version, created_at FROM reports WHERE company_id=:id ORDER BY version DESC LIMIT 1"
                    ),
                    {"id": company_id},
                )
            )
            .mappings()
            .first()
        )
    return {
        "company": dict(comp),
        "evidence": [dict(r) for r in evidence],
        "registry_records": [dict(r) for r in registry],
        "claims": [dict(r) for r in claims],
        "risk_flags": [dict(r) for r in flags],
        "opportunities": [dict(r) for r in opps],
        "latest_scorecard": dict(scorecard) if scorecard else None,
        "latest_report": dict(report) if report else None,
    }


@router.get("/risk/flags")
async def list_risk_flags(
    request: Request,
    user: User,
    severity: str | None = Query(None),
    status: str | None = Query(None),
) -> list[dict[str, object]]:
    clauses = []
    params: dict[str, object] = {}
    if severity:
        clauses.append("rf.severity = :sev")
        params["sev"] = severity
    if status:
        clauses.append("rf.resolution_status = :st")
        params["st"] = status
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    async with request.app.state.engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    f"""SELECT rf.id, rf.job_id, rf.company_id, c.name AS company_name,
                               rf.rule_id, rf.rule_version, rf.severity, rf.title,
                               rf.explanation, rf.remediation, rf.escalate,
                               rf.resolution_status, rf.observed_at
                        FROM risk_flags rf
                        JOIN companies c ON c.id = rf.company_id
                        {where}
                        ORDER BY rf.observed_at DESC LIMIT 100"""
                ),
                params,
            )
        ).mappings()
        return [dict(r) for r in rows]


class FlagResolution(BaseModel):
    resolution_status: str


@router.post("/risk/flags/{flag_id}/resolve", dependencies=[Depends(rate_limit)])
async def resolve_risk_flag(
    flag_id: UUID, body: FlagResolution, request: Request, user: User
) -> dict[str, object]:
    if user.role == "read-only":
        raise HTTPException(403, "Resolving risk flags requires write access")
    if body.resolution_status not in {"open", "resolved", "dismissed"}:
        raise HTTPException(422, "Invalid resolution status")
    async with request.app.state.engine.begin() as conn:
        updated = (
            (
                await conn.execute(
                    text(
                        """UPDATE risk_flags SET resolution_status = :st
                           WHERE id = :id RETURNING id, resolution_status"""
                    ),
                    {"id": flag_id, "st": body.resolution_status},
                )
            )
            .mappings()
            .first()
        )
        if not updated:
            raise HTTPException(404, "Risk flag not found")
        return dict(updated)


@router.get("/opportunities")
async def list_opportunities(
    request: Request, user: User
) -> list[dict[str, object]]:
    async with request.app.state.engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    """SELECT o.id, o.job_id, o.company_id, c.name AS company_name,
                              o.service_slug, o.service_name, o.priority,
                              o.is_explicit_need, o.rationale, o.discovery_questions,
                              o.uncertainty, o.created_at
                       FROM opportunities o
                       JOIN companies c ON c.id = o.company_id
                       ORDER BY o.is_explicit_need DESC, o.created_at DESC
                       LIMIT 100"""
                )
            )
        ).mappings()
        return [dict(r) for r in rows]


@router.get("/reports")
async def list_reports(request: Request, user: User) -> list[dict[str, object]]:
    async with request.app.state.engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    """SELECT r.id, r.job_id, r.company_id, c.name AS company_name,
                              r.version, r.report_version, s.routing,
                              s.verification_score, s.risk_score, s.opportunity_score,
                              r.created_at
                       FROM reports r
                       JOIN companies c ON c.id = r.company_id
                       JOIN scorecards s ON s.id = r.scorecard_id
                       ORDER BY r.created_at DESC LIMIT 100"""
                )
            )
        ).mappings()
        return [dict(r) for r in rows]


@router.get("/admin/overview")
async def admin_overview(request: Request, user: User) -> dict[str, object]:
    if user.role not in {"admin", "analyst"}:
        raise HTTPException(403, "Admin or analyst role required")
    cfg = request.app.state.settings
    async with request.app.state.engine.connect() as conn:
        users = (
            await conn.execute(
                text("SELECT id, username, role, active, created_at FROM users ORDER BY created_at")
            )
        ).mappings()
        catalogue = (
            await conn.execute(
                text("SELECT slug, name, description, active FROM service_catalogue ORDER BY name")
            )
        ).mappings()
    return {
        "users": [dict(u) for u in users],
        "service_catalogue": [dict(s) for s in catalogue],
        "config": {
            "free_only": cfg.free_only,
            "llm_provider": cfg.llm_provider,
            "groq_configured": bool(cfg.groq_api_key.get_secret_value().strip()),
            "groq_model": cfg.groq_model or None,
            "groq_fallback_model": cfg.groq_fallback_model or None,
            "ollama_model": cfg.ollama_model or None,
            "search_credits_per_job": cfg.search_credits_per_job,
            "firecrawl_pages_per_job": cfg.firecrawl_pages_per_job,
            "tavily_monthly_limit": cfg.tavily_monthly_limit,
            "firecrawl_monthly_limit": cfg.firecrawl_monthly_limit,
            "companies_house_configured": bool(
                cfg.companies_house_api_key.get_secret_value().strip()
            ),
            "crm_sandbox_configured": len(
                cfg.crm_webhook_secret.get_secret_value()
            )
            >= 32,
        },
    }


@router.get("/crm/outbox")
async def crm_outbox_list(request: Request, user: User) -> list[dict[str, object]]:
    if user.role not in {"admin", "analyst"}:
        raise HTTPException(403, "Admin or analyst role required")
    async with request.app.state.engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    """SELECT id, job_id, lead_id, company_id, crm_external_id,
                              report_id, status, attempts, last_error, delivered_at, created_at
                       FROM crm_outbox
                       ORDER BY created_at DESC
                       LIMIT 100"""
                )
            )
        ).mappings()
        return [dict(r) for r in rows]


@router.post(
    "/webhooks/crm",
    status_code=202,
    dependencies=[Depends(rate_limit)],
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": LeadInput.model_json_schema()}},
        }
    },
)
async def crm(
    request: Request,
    x_crm_event_id: Annotated[UUID, Header()],
    x_crm_timestamp: Annotated[str, Header(pattern=r"^\d{10}$")],
    x_crm_signature: Annotated[str, Header(max_length=64)],
) -> Receipt:
    secret = request.app.state.settings.crm_webhook_secret.get_secret_value()
    if len(secret) < 32:
        raise HTTPException(503, "CRM sandbox is unconfigured")
    if abs(time.time() - int(x_crm_timestamp)) > 300:
        raise HTTPException(401, "Expired CRM timestamp")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 32768:
            raise HTTPException(413, "CRM payload too large")
        body.extend(chunk)
    signed = f"{x_crm_timestamp}.{x_crm_event_id}.".encode() + body
    expected = hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected.encode(), x_crm_signature.encode()):
        raise HTTPException(401, "Invalid CRM signature")
    try:
        lead = LeadInput.model_validate_json(body)
    except ValidationError as exc:
        raise HTTPException(422, "Invalid CRM lead payload") from exc
    if not lead.crm_external_id:
        raise HTTPException(422, "CRM external ID required")
    async with request.app.state.engine.begin() as conn:
        return await ingest(
            conn, lead, "crm", lead.crm_external_id, None, x_crm_event_id
        )
