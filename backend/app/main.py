import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Literal

from asyncpg.exceptions import PostgresError  # type: ignore[import-untyped]
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import create_async_engine

from app.access import RateLimiter
from app.routes import router
from app.settings import Settings


class Readiness(BaseModel):
    status: Literal["ready", "degraded"]
    database: bool
    queue: bool
    checked_at: datetime


def parse_allowed_origins(raw: str) -> list[str]:
    """Parse explicit non-wildcard CORS origins from configuration."""
    return [
        origin.strip().rstrip("/")
        for origin in raw.split(",")
        if origin.strip() and origin.strip() != "*"
    ]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = Settings()
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    redis = Redis.from_url(settings.redis_url, socket_connect_timeout=2)
    app.state.engine = engine
    app.state.settings = settings
    app.state.redis = redis
    app.state.rate_limiter = RateLimiter(settings.api_rate_limit_per_minute)
    try:
        yield
    finally:
        await redis.aclose()
        await engine.dispose()


<<<<<<< Updated upstream
app = FastAPI(title="VE Intelligence", version="0.1.0", lifespan=lifespan)
_origins = [o.strip() for o in Settings().allowed_origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_origin_regex=r"https://.*\.vercel\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)
=======
def build_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or Settings()
    application = FastAPI(title="VE Intelligence", version="0.1.0", lifespan=lifespan)
    origins = parse_allowed_origins(cfg.allowed_origins)
    if origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=False,
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=[
                "Authorization",
                "Content-Type",
                "Idempotency-Key",
                "Last-Event-ID",
            ],
        )
    application.include_router(router)
>>>>>>> Stashed changes

    @application.get("/api/v1/health/live")
    async def live() -> dict[str, str]:
        return {"status": "live"}

    @application.get(
        "/api/v1/health/ready",
        response_model=Readiness,
        responses={503: {"model": Readiness}},
    )
    async def ready(request: Request, response: Response) -> Readiness:
        database, queue = await asyncio.gather(
            database_ready(request), queue_ready(request)
        )
        healthy = database and queue
        response.status_code = 200 if healthy else 503
        return Readiness(
            status="ready" if healthy else "degraded",
            database=database,
            queue=queue,
            checked_at=datetime.now(UTC),
        )

    return application


async def database_ready(request: Request) -> bool:
    try:
        async with asyncio.timeout(3), request.app.state.engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        return True
    except (OSError, SQLAlchemyError, PostgresError):
        return False


async def queue_ready(request: Request) -> bool:
    try:
        async with asyncio.timeout(3):
            return bool(await request.app.state.redis.ping())
    except (TimeoutError, OSError, RedisError):
        return False


app = build_app()
