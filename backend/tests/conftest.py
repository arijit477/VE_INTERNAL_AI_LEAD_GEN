import asyncio
import os
import secrets
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

ROOT = Path(__file__).resolve().parents[1]


async def database_ddl(url: str, sql: str) -> None:
    engine = create_async_engine(url, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as conn:
            await conn.execute(text(sql))
    finally:
        await engine.dispose()


@pytest.fixture
def isolated(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    if os.getenv("VE_INTEGRATION_TEST") != "1":
        pytest.skip("Run the documented test-intake command with PostgreSQL and Redis")
    admin = os.environ["DATABASE_URL"]
    url = make_url(admin)
    if url.host not in {"127.0.0.1", "localhost", "::1"}:
        pytest.fail(
            "Intake integration tests require an isolated loopback PostgreSQL server"
        )
    name = "ve_test_" + uuid4().hex
    asyncio.run(database_ddl(admin, "CREATE DATABASE " + name))
    try:
        monkeypatch.setenv(
            "DATABASE_URL", url.set(database=name).render_as_string(hide_password=False)
        )
        monkeypatch.setenv("TASK_QUEUE", name)
        monkeypatch.setenv("CRM_WEBHOOK_SECRET", secrets.token_hex(32))
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, check=True
        )
        yield
    finally:
        asyncio.run(database_ddl(admin, "DROP DATABASE " + name))


