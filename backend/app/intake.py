"""Validated intake and its single PostgreSQL transaction."""

import hashlib
import ipaddress
import re
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import tldextract
from fastapi import HTTPException
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    HttpUrl,
    field_validator,
)
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

# Use the bundled suffix snapshot, including private suffixes, without network requests.
suffixes = tldextract.TLDExtract(
    suffix_list_urls=(), cache_dir=None, include_psl_private_domains=True
)


class LeadInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    company_name: str = Field(min_length=1, max_length=200)
    website: HttpUrl | None = None
    business_email: EmailStr | None = None
    country: str | None = Field(default=None, pattern=r"^[A-Za-z]{2}$")
    registration_number: str | None = Field(default=None, min_length=1, max_length=100)
    inquiry_summary: str | None = Field(default=None, max_length=4000)
    crm_external_id: str | None = Field(default=None, min_length=1, max_length=128)
    received_at: AwareDatetime | None = None

    @field_validator("website")
    @classmethod
    def public_domain(cls, value: HttpUrl | None) -> HttpUrl | None:
        if value:
            host = value.host or ""
            if (
                value.username
                or value.password
                or not suffixes(host).top_domain_under_public_suffix
            ):
                raise ValueError("Supply a public company website without credentials")
            try:
                ipaddress.ip_address(host.strip("[]"))
            except ValueError:
                return value
            raise ValueError("Supply a domain name")
        return value

    @field_validator("country")
    @classmethod
    def uppercase(cls, value: str | None) -> str | None:
        return value.upper() if value else None


class Receipt(BaseModel):
    lead_id: UUID
    job_id: UUID
    company_id: UUID


async def ingest(
    conn: AsyncConnection,
    lead: LeadInput,
    scope: str,
    key: str,
    actor: UUID | None,
    event: UUID | None = None,
) -> Receipt:
    if event:
        receipt = await conn.scalar(
            text("""INSERT INTO webhook_receipts(event_id) VALUES (:event)
            ON CONFLICT DO NOTHING RETURNING event_id"""),
            {"event": event},
        )
        if not receipt:
            raise HTTPException(409, "CRM event already received")
    # Serialize even the first request for a key. Hash collisions only serialize unrelated work.
    await conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:identity,0))"),
        {"identity": f"{scope}/{key}"},
    )
    digest = hashlib.sha256(lead.model_dump_json().encode()).hexdigest()
    existing = (
        (
            await conn.execute(
                text("""SELECT l.id AS lead_id,j.id AS job_id,l.company_id,l.payload_hash
        FROM leads l JOIN research_jobs j ON j.lead_id=l.id
        WHERE l.intake_scope=:scope AND l.intake_key=:key"""),
                {"scope": scope, "key": key},
            )
        )
        .mappings()
        .first()
    )
    if existing:
        if existing["payload_hash"] != digest:
            raise HTTPException(
                409, "Intake key already belongs to different lead content"
            )
        return Receipt.model_validate(existing)
    domain = (
        suffixes(lead.website.host or "").top_domain_under_public_suffix
        if lead.website
        else None
    )
    company_id = await conn.scalar(
        text("""INSERT INTO companies(id,name,normalized_name,domain,country)
        VALUES (:id,:name,:normalized,:domain,:country)
        ON CONFLICT (normalized_name,domain,(COALESCE(country,''))) WHERE domain IS NOT NULL
        DO UPDATE SET normalized_name=EXCLUDED.normalized_name RETURNING id"""),
        {
            "id": uuid4(),
            "name": lead.company_name,
            "normalized": re.sub(r"\s+", " ", lead.company_name.casefold()),
            "domain": domain,
            "country": lead.country,
        },
    )
    ids = Receipt(lead_id=uuid4(), job_id=uuid4(), company_id=company_id)
    params: dict[str, Any] = {
        **lead.model_dump(mode="json"),
        **ids.model_dump(),
        "received_at": lead.received_at or datetime.now(UTC),
        "source": "crm" if event else "manual",
        "actor": actor,
        "scope": scope,
        "key": key,
        "digest": digest,
    }
    await conn.execute(
        text("""INSERT INTO leads(id,company_id,company_name,website,business_email,country,
        registration_number,inquiry_summary,crm_external_id,received_at,source,created_by,intake_scope,intake_key,payload_hash)
        VALUES (:lead_id,:company_id,:company_name,:website,:business_email,:country,:registration_number,
        :inquiry_summary,:crm_external_id,:received_at,:source,:actor,:scope,:key,:digest)"""),
        params,
    )
    await conn.execute(
        text(
            "INSERT INTO research_jobs(id,lead_id,status) VALUES (:job_id,:lead_id,'QUEUED')"
        ),
        params,
    )
    await conn.execute(
        text("""INSERT INTO research_events(job_id,kind,message) VALUES
        (:job_id,'RECEIVED','Lead received'),(:job_id,'QUEUED','Research queued')"""),
        params,
    )
    await conn.execute(
        text("INSERT INTO outbox_events(job_id) VALUES (:job_id)"), params
    )
    return ids
