"""PostgreSQL outbox dispatcher and idempotent Celery consumer."""

import asyncio
import logging
from uuid import UUID

from celery import Celery  # type: ignore[import-untyped]
from kombu.exceptions import OperationalError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.settings import Settings
from app.workflows.graph import ResearchWorkflow, transition_job

settings = Settings()
logger = logging.getLogger(__name__)
celery = Celery("ve", broker=settings.redis_url)
celery.conf.update(
    task_default_queue=settings.task_queue,
    task_serializer="json",
    accept_content=["json"],
    task_ignore_result=True,
    worker_prefetch_multiplier=1,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    broker_transport_options={"socket_connect_timeout": 3, "socket_timeout": 5},
)


async def record_acceptance(job_id: UUID, db_url: str | None = None) -> bool:
    engine = create_async_engine(db_url or Settings().database_url)
    try:
        async with engine.begin() as conn:
            row = await conn.scalar(
                text("""UPDATE outbox_events SET delivered_at=now()
                WHERE job_id=:id AND delivered_at IS NULL RETURNING job_id"""),
                {"id": job_id},
            )
            if row:
                await conn.execute(
                    text("UPDATE research_jobs SET accepted_at=now() WHERE id=:id"),
                    {"id": job_id},
                )
                await conn.execute(
                    text("""INSERT INTO research_events(job_id,kind,message) VALUES
                    (:id,'WORKER_ACCEPTED','Worker received the queued research job')"""),
                    {"id": job_id},
                )
                return True
            return False
    finally:
        await engine.dispose()


async def execute_workflow(job_id: UUID, db_url: str | None = None) -> str:
    runtime_settings = Settings()
    engine = create_async_engine(db_url or runtime_settings.database_url)
    try:
        workflow = ResearchWorkflow(engine, runtime_settings)
        state = await workflow.run(job_id)
        return str(state.get("final_status", "COMPLETED"))
    except Exception as exc:
        logger.exception("Workflow execution failed for job %s", job_id)
        async with engine.begin() as conn:
            await transition_job(
                conn,
                job_id,
                "FAILED",
                "FAILED",
                f"Research workflow failed: {type(exc).__name__}",
                error_text=f"{type(exc).__name__}: {exc}",
            )
        return "FAILED"
    finally:
        await engine.dispose()


@celery.task(name="ve.accept_research")  # type: ignore[untyped-decorator]
def accept_research(job_id: str) -> None:
    uid = UUID(job_id)
    claimed = asyncio.run(record_acceptance(uid))
    if claimed:
        asyncio.run(execute_workflow(uid))


async def dispatch_one(engine: AsyncEngine) -> bool:
    async with engine.begin() as conn:
        row = (
            (
                await conn.execute(
                    text("""SELECT job_id,attempts FROM outbox_events
            WHERE delivered_at IS NULL AND next_attempt_at <= now() ORDER BY next_attempt_at
            LIMIT 1 FOR UPDATE SKIP LOCKED""")
                )
            )
            .mappings()
            .first()
        )
        if not row:
            return False
        try:
            await asyncio.to_thread(
                celery.send_task,
                "ve.accept_research",
                args=[str(row["job_id"])],
                retry=False,
                queue=settings.task_queue,
            )
            delay = 300  # Redeliver if a published message never reaches the consumer.
        except (OperationalError, OSError):
            logger.warning("Broker unavailable; queued delivery retained")
            delay = min(60, 2 ** min(6, row["attempts"]))
        await conn.execute(
            text("""UPDATE outbox_events SET attempts=attempts+1,
            next_attempt_at=now()+make_interval(secs => :delay) WHERE job_id=:id"""),
            {"id": row["job_id"], "delay": delay},
        )
    return True


async def dispatch() -> None:
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    try:
        while True:
            try:
                if await dispatch_one(engine):
                    continue
            except (OSError, SQLAlchemyError):
                logger.warning("Database unavailable; dispatcher will retry")
            await asyncio.sleep(1)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(dispatch())