"""Atomic PostgreSQL accounting shared by every worker."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from app.providers.contracts import CompanyRequest, Failure, Outcome
from app.settings import Settings


async def reserve(
    conn: AsyncConnection,
    config: Settings,
    provider: str,
    cost: int,
    req: CompanyRequest,
    token: UUID,
) -> None:
    if not cost:
        return
    # One lock per provider covers global, job and company caps in a short transaction.
    await conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
        {"key": "quota/" + provider},
    )
    month = datetime.now(UTC).date().replace(day=1)
    p = {
        "provider": provider,
        "month": month,
        "job": req.job_id,
        "company": req.company_id,
        "id": token,
        "cost": cost,
    }
    sums = (
        (
            await conn.execute(
                text("""SELECT
        COALESCE(sum(COALESCE(charged,reserved)) FILTER(WHERE month=:month),0) AS global_used,
        COALESCE(sum(COALESCE(charged,reserved)) FILTER(WHERE job_id=:job),0) AS job_used,
        COALESCE(sum(COALESCE(charged,reserved)) FILTER(WHERE company_id=:company AND month=:month),0) AS company_used,
        count(*) FILTER(WHERE job_id=:job AND COALESCE(charged,reserved)>0) AS job_pages,
        count(*) FILTER(WHERE company_id=:company AND month=:month AND COALESCE(charged,reserved)>0) AS company_pages
        FROM quota_reservations WHERE provider=:provider AND (month=:month OR job_id=:job)"""),
                p,
            )
        )
        .mappings()
        .one()
    )
    if provider == "tavily":
        limit = config.tavily_monthly_limit
        allowed = (
            max(sums["company_used"], sums["job_used"]) + cost
            <= config.search_credits_per_job
        )
    elif provider == "firecrawl":
        limit = config.firecrawl_monthly_limit
        allowed = (
            max(sums["company_pages"], sums["job_pages"]) + 1
            <= config.firecrawl_pages_per_job
        )
    else:
        raise Failure(Outcome.DISABLED)
    if not allowed or sums["global_used"] + cost > limit:
        raise Failure(Outcome.QUOTA)
    await conn.execute(
        text("""INSERT INTO quota_reservations(id,provider,month,job_id,company_id,reserved)
        VALUES(:id,:provider,:month,:job,:company,:cost)"""),
        p,
    )


async def usage(conn: AsyncConnection, config: Settings) -> list[dict[str, object]]:
    month = datetime.now(UTC).date().replace(day=1)
    ledger = (
        await conn.execute(
            text("""SELECT provider,
        COALESCE(sum(reserved) FILTER(WHERE charged IS NULL),0) AS held,
        COALESCE(sum(charged),0) AS used FROM quota_reservations WHERE month=:month GROUP BY provider"""),
            {"month": month},
        )
    ).mappings()
    credits = {row["provider"]: row for row in ledger}
    stats = {
        r["provider"]: r
        for r in (
            await conn.execute(
                text("""SELECT provider,count(*) AS n,
        count(*) FILTER(WHERE cache_hit) AS hits,count(*) FILTER(WHERE outcome='rate_limited') AS limited,
        count(*) FILTER(WHERE outcome='quota_exhausted') AS blocked FROM provider_usage_logs
        WHERE created_at >= cast(:month AS date)::timestamp AT TIME ZONE 'UTC' GROUP BY provider"""),
                {"month": month},
            )
        ).mappings()
    }
    health = {
        r["provider"]: r["retry_at"]
        for r in (
            await conn.execute(text("SELECT provider,retry_at FROM provider_health"))
        ).mappings()
    }
    output = []
    for name in ("dns", "rdap", "website", "tavily", "firecrawl"):
        limit = {
            "tavily": config.tavily_monthly_limit,
            "firecrawl": config.firecrawl_monthly_limit,
        }.get(name)
        enabled = {
            "tavily": bool(
                config.tavily_api_key.get_secret_value()
                and config.tavily_free_plan_confirmed
                and limit
            ),
            "firecrawl": bool(
                config.firecrawl_api_key.get_secret_value()
                and config.firecrawl_free_plan_confirmed
                and limit
            ),
        }.get(name, True)
        row = credits.get(name)
        held, used = (int(row["held"]), int(row["used"])) if row else (0, 0)
        data = stats.get(name)
        output.append(
            {
                "provider": name,
                "configured": enabled,
                "month": month,
                "allowance": limit,
                "charged": used,
                "reserved": held,
                "remaining": None if limit is None else max(0, limit - used - held),
                "requests": data["n"] if data else 0,
                "cache_hits": data["hits"] if data else 0,
                "rate_limited": data["limited"] if data else 0,
                "quota_blocked": data["blocked"] if data else 0,
                "retry_at": health.get(name),
            }
        )
    return output
