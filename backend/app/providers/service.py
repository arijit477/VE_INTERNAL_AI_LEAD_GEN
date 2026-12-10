import argparse
import asyncio
import hashlib
import random
import time
from uuid import UUID, uuid4

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

from app.providers.adapters import DNS, RDAP, Firecrawl, Tavily, Website
from app.providers.contracts import Adapter, CompanyRequest, Failure, Outcome, Result
from app.providers.network import PublicHTTP
from app.providers.store import reserve
from app.settings import Settings


class ProviderService:
    def __init__(self, engine: AsyncEngine, config: Settings):
        self.engine = engine
        self.config = config
        net = PublicHTTP(self.throttle, config.provider_timeout_seconds)
        self.adapters: dict[str, Adapter] = {
            "website": Website(net),
            "dns": DNS(net),
            "rdap": RDAP(net),
            "tavily": Tavily(config),
            "firecrawl": Firecrawl(config, net),
        }

    async def throttle(self, host: str, delay: float) -> None:
        if delay > self.config.provider_timeout_seconds:
            raise Failure(Outcome.RATE)
        async with self.engine.begin() as conn:
            slot = await conn.scalar(
                text("""INSERT INTO provider_host_limits(host,last_slot) VALUES(:host,clock_timestamp())
                ON CONFLICT(host) DO UPDATE SET last_slot=greatest(clock_timestamp(),
                    provider_host_limits.last_slot+make_interval(secs=>:delay))
                RETURNING extract(epoch FROM last_slot-clock_timestamp())"""),
                {"host": host, "delay": delay},
            )
            if float(slot) >= self.config.provider_timeout_seconds:
                raise Failure(Outcome.BUSY)
        await asyncio.sleep(max(0, float(slot)))

    async def request(self, job: UUID) -> CompanyRequest:
        async with self.engine.connect() as conn:
            row = (
                (
                    await conn.execute(
                        text("""SELECT j.id AS job_id,c.id AS company_id,c.name,c.domain,l.website
                FROM research_jobs j JOIN leads l ON l.id=j.lead_id JOIN companies c ON c.id=l.company_id
                WHERE j.id=:job"""),
                        {"job": job},
                    )
                )
                .mappings()
                .first()
            )
        if not row:
            raise ValueError("Unknown research job")
        return CompanyRequest.model_validate(row)

    async def run(self, job: UUID, provider: str) -> Result:
        req = await self.request(job)
        outcome = await self.collect(req, self.adapters[provider])
        # Only a successful but empty public page qualifies for a cache-only fallback.
        if (
            provider == "website"
            and outcome.outcome == Outcome.EMPTY
            and self.adapters["firecrawl"].available()
        ):
            return await self.collect(req, self.adapters["firecrawl"])
        return outcome

    async def collect(self, req: CompanyRequest, adapter: Adapter) -> Result:
        started = time.monotonic()
        token = uuid4()
        try:
            cache_key = hashlib.sha256(adapter.cache_key(req).encode()).hexdigest()
            p = {
                "company": req.company_id,
                "provider": adapter.name,
                "key": cache_key,
                "token": token,
                "lease": self.config.provider_timeout_seconds + 15,
            }
            async with self.engine.begin() as conn:
                await conn.execute(
                    text("""INSERT INTO source_fetches(company_id,provider,key_hash)
                    VALUES(:company,:provider,:key) ON CONFLICT DO NOTHING"""),
                    p,
                )
                row = (
                    (
                        await conn.execute(
                            text("""SELECT payload,expires_at>now() AS fresh,lease_until>now() AS busy
                    FROM source_fetches WHERE company_id=:company AND provider=:provider AND key_hash=:key
                    FOR UPDATE"""),
                            p,
                        )
                    )
                    .mappings()
                    .one()
                )
                if row["fresh"] and row["payload"]:
                    cached = Result.model_validate(row["payload"])
                    cached.cached = True
                    await self.log(conn, req, adapter, cached, started)
                    return cached
                if not adapter.available():
                    raise Failure(Outcome.DISABLED)
                if row["busy"]:
                    raise Failure(Outcome.BUSY)
                if await conn.scalar(
                    text(
                        "SELECT retry_at>now() FROM provider_health WHERE provider=:provider"
                    ),
                    p,
                ):
                    raise Failure(Outcome.RATE)
                await reserve(
                    conn, self.config, adapter.name, adapter.max_cost, req, token
                )
                await conn.execute(
                    text("""UPDATE source_fetches SET lease=:token,lease_until=now()+make_interval(secs=>:lease)
                    WHERE company_id=:company AND provider=:provider AND key_hash=:key"""),
                    p,
                )
        except Failure as exc:
            outcome = Result(outcome=exc.outcome)
            async with self.engine.begin() as conn:
                await self.log(conn, req, adapter, outcome, started)
            return outcome

        cost: int | None = None
        cooldown = 0
        try:
            async with asyncio.timeout(self.config.provider_timeout_seconds):
                for attempt in range(2):
                    try:
                        outcome, reported = await adapter.fetch(req)
                        if type(reported) is not int or reported < 0:
                            raise Failure(Outcome.INVALID)
                        cost = reported
                        break
                    except (httpx.TransportError, OSError, Failure) as exc:
                        retryable = not isinstance(exc, Failure) or (
                            exc.outcome == Outcome.UNAVAILABLE and not exc.cooldown
                        )
                        if adapter.max_cost or attempt or not retryable:
                            raise
                        await asyncio.sleep(0.15 + random.uniform(0, 0.2))
        except Failure as exc:
            outcome = Result(outcome=exc.outcome)
            cooldown = exc.cooldown
            cost = exc.spent
        except (TimeoutError, httpx.TimeoutException):
            outcome = Result(outcome=Outcome.TIMEOUT)
        except (httpx.HTTPError, OSError):
            outcome = Result(outcome=Outcome.UNAVAILABLE)
        except (KeyError, ValueError, TypeError, AttributeError):
            outcome = Result(outcome=Outcome.INVALID)

        days = {
            "domain": self.config.domain_cache_days,
            "search": self.config.reputation_cache_days,
        }.get(adapter.capability, self.config.website_cache_days)
        async with self.engine.begin() as conn:
            if adapter.max_cost and cost is not None:
                await conn.execute(
                    text("UPDATE quota_reservations SET charged=:cost WHERE id=:token"),
                    {"cost": cost, "token": token},
                )
            if cost is not None and cost > adapter.max_cost:
                # Account for the real debit and suspend the changed operation.
                outcome = Result(outcome=Outcome.INVALID)
                cooldown = 86400
            cacheable = outcome.outcome in (Outcome.OK, Outcome.EMPTY)
            await conn.execute(
                text("""UPDATE source_fetches SET lease=NULL,lease_until=NULL,
                payload=cast(:payload AS jsonb),expires_at=now()+make_interval(days=>:days)
                WHERE company_id=:company AND provider=:provider AND key_hash=:key AND lease=:token"""),
                {
                    **p,
                    "payload": outcome.model_dump_json() if cacheable else None,
                    "days": days,
                },
            )
            if outcome.outcome in (Outcome.OK, Outcome.EMPTY):
                await conn.execute(
                    text("""UPDATE provider_health SET failures=0
                    WHERE provider=:provider AND (retry_at IS NULL OR retry_at<=now())"""),
                    p,
                )
            elif cooldown or outcome.outcome in (
                Outcome.UNAVAILABLE,
                Outcome.TIMEOUT,
                Outcome.RATE,
                Outcome.INVALID,
            ):
                await conn.execute(
                    text("""INSERT INTO provider_health(provider,failures,retry_at)
                    VALUES(:provider,1,CASE WHEN :seconds>0 THEN now()+make_interval(secs=>:seconds) END)
                    ON CONFLICT(provider) DO UPDATE SET failures=provider_health.failures+1,
                    retry_at=greatest(provider_health.retry_at,CASE WHEN :seconds>0 OR provider_health.failures>=2
                    THEN now()+make_interval(secs=>greatest(30,:seconds)) END)"""),
                    {"provider": adapter.name, "seconds": cooldown},
                )
            await self.log(conn, req, adapter, outcome, started)
        return outcome

    async def log(
        self,
        conn: AsyncConnection,
        req: CompanyRequest,
        adapter: Adapter,
        result: Result,
        start: float,
    ) -> None:
        await conn.execute(
            text("""INSERT INTO provider_usage_logs(job_id,provider,outcome,cache_hit,elapsed_ms)
            VALUES(:job,:provider,:outcome,:hit,:ms)"""),
            {
                "job": req.job_id,
                "provider": adapter.name,
                "outcome": result.outcome.value,
                "hit": result.cached,
                "ms": int((time.monotonic() - start) * 1000),
            },
        )


async def cli(job: UUID, provider: str) -> None:
    config = Settings()
    engine = create_async_engine(config.database_url)
    try:
        print(
            (await ProviderService(engine, config).run(job, provider)).model_dump_json(
                indent=2
            )
        )
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Run a public-source provider for an existing development job"
    )
    parser.add_argument("job", type=UUID)
    parser.add_argument(
        "provider", choices=["dns", "rdap", "website", "tavily", "firecrawl"]
    )
    args = parser.parse_args()
    asyncio.run(cli(args.job, args.provider))
