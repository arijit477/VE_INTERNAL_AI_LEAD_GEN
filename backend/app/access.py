"""Scoped personal access tokens for internal clients."""

import argparse
import asyncio
import hashlib
import secrets
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.settings import Settings


class Actor(BaseModel):
    id: UUID
    role: str


def fingerprint(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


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
                            "SELECT id,role FROM users WHERE token_hash=:hash AND active"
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


async def provision(username: str, role: str) -> str:
    token = secrets.token_urlsafe(32)
    engine = create_async_engine(Settings().database_url)
    try:
        async with engine.begin() as conn:
            await conn.execute(
                text("""INSERT INTO users(id,username,role,token_hash)
                VALUES (:id,:name,:role,:hash)"""),
                {
                    "id": uuid4(),
                    "name": username,
                    "role": role,
                    "hash": fingerprint(token),
                },
            )
    finally:
        await engine.dispose()
    return token


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Create an internal user and show its token once."
    )
    parser.add_argument("username")
    parser.add_argument("role", choices=["admin", "sales", "analyst", "read-only"])
    args = parser.parse_args()
    print(asyncio.run(provision(args.username, args.role)))
