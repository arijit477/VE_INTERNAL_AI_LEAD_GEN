"""Scoped personal access tokens and password authentication for internal users."""

import argparse
import asyncio
import hashlib
<<<<<<< Updated upstream
import hmac
=======
import logging
>>>>>>> Stashed changes
import secrets
import time
from collections import defaultdict, deque
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.settings import Settings

<<<<<<< Updated upstream
PBKDF2_ITERATIONS = 600_000
=======
logger = logging.getLogger(__name__)


class RateLimiter:
    """Bounded in-memory sliding-window rate limiter for sensitive API routes."""

    def __init__(self, limit_per_minute: int, window_seconds: float = 60.0):
        self.limit = max(1, limit_per_minute)
        self.window = max(1.0, window_seconds)
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - self.window
        if key not in self._hits and len(self._hits) >= 10_000:
            self._hits.clear()
        bucket = self._hits[key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= self.limit:
            retry_after = max(1, int(bucket[0] + self.window - now) + 1)
            return False, retry_after
        bucket.append(now)
        return True, 0


async def rate_limit(request: Request) -> None:
    limiter: RateLimiter | None = getattr(request.app.state, "rate_limiter", None)
    if limiter is None:
        return
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        subject = fingerprint(auth_header[7:].strip())[:16]
    elif request.client and request.client.host:
        subject = request.client.host
    else:
        subject = "anonymous"
    key = f"{request.url.path}:{subject}"
    allowed, retry_after = limiter.check(key)
    if not allowed:
        logger.warning("API rate limit exceeded path=%s subject=%s", request.url.path, subject)
        raise HTTPException(
            429,
            "Rate limit exceeded; retry shortly",
            headers={"Retry-After": str(retry_after)},
        )
>>>>>>> Stashed changes


class Actor(BaseModel):
    id: UUID
    username: str = ""
    role: str


def fingerprint(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("ascii"), PBKDF2_ITERATIONS
    ).hex()
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${dk}"


def verify_password(password: str, stored_hash: str | None) -> bool:
    if not stored_hash or not stored_hash.startswith("pbkdf2_sha256$"):
        return False
    parts = stored_hash.split("$", 3)
    if len(parts) != 4:
        return False
    try:
        iterations = int(parts[1])
    except ValueError:
        return False
    salt = parts[2]
    expected = parts[3]
    actual = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("ascii"), iterations
    ).hex()
    return hmac.compare_digest(actual, expected)


async def authenticated(
    request: Request,
    auth: Annotated[
        HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
    ],
) -> Actor:
    if auth and len(auth.credentials) <= 256:
        async with request.app.state.engine.connect() as conn:
            row = (
                (
                    await conn.execute(
                        text(
                            "SELECT id, username, role FROM users WHERE token_hash=:hash AND active"
                        ),
                        {"hash": fingerprint(auth.credentials)},
                    )
                )
                .mappings()
                .first()
            )
            if row:
                return Actor.model_validate(row)
    logger.warning("Rejected unauthenticated API request path=%s", request.url.path)
    raise HTTPException(
        401, "Valid access token required", headers={"WWW-Authenticate": "Bearer"}
    )


async def provision(username: str, role: str, password: str | None = None) -> str:
    token = secrets.token_urlsafe(32)
    pw_hash = hash_password(password) if password else None
    engine = create_async_engine(Settings().database_url)
    try:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    """INSERT INTO users(id, username, role, token_hash, password_hash)
                       VALUES (:id, :name, :role, :hash, :pw)
                       ON CONFLICT (username) DO UPDATE
                       SET role = EXCLUDED.role,
                           token_hash = EXCLUDED.token_hash,
                           password_hash = COALESCE(EXCLUDED.password_hash, users.password_hash),
                           active = true"""
                ),
                {
                    "id": uuid4(),
                    "name": username,
                    "role": role,
                    "hash": fingerprint(token),
                    "pw": pw_hash,
                },
            )
    finally:
        await engine.dispose()
    return token


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("username")
    parser.add_argument("role", choices=["admin", "sales", "analyst", "read-only"])
    parser.add_argument("--password", default=None)
    args = parser.parse_args()
    print(asyncio.run(provision(args.username, args.role, args.password)))


if __name__ == "__main__":
    main()
