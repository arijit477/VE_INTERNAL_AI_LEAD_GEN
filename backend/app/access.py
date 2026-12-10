"""Scoped personal access tokens and password authentication for internal users."""

import argparse
import asyncio
import hashlib
import hmac
import secrets
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.settings import Settings

PBKDF2_ITERATIONS = 600_000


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
