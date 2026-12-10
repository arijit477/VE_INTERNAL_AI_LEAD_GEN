"""PostgreSQL-backed LangGraph checkpoint saver."""

import base64
import json
from collections.abc import AsyncIterator, Iterator, Sequence
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
    get_checkpoint_id,
)
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine


def _encode(serde: Any, value: Any) -> dict[str, str]:
    kind, raw = serde.dumps_typed(value)
    return {"type": kind, "data": base64.b64encode(raw).decode("ascii")}


def _decode(serde: Any, payload: dict[str, str]) -> Any:
    return serde.loads_typed(
        (payload["type"], base64.b64decode(payload["data"].encode("ascii")))
    )


class PostgresCheckpointSaver(BaseCheckpointSaver[str]):
    def __init__(self, engine: AsyncEngine):
        super().__init__()
        self.engine = engine

    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        configurable = config.get("configurable", {})
        thread_id = str(configurable.get("thread_id", ""))
        checkpoint_ns = str(configurable.get("checkpoint_ns", ""))
        checkpoint_id = get_checkpoint_id(config)
        if not thread_id:
            return None

        async with self.engine.connect() as conn:
            if checkpoint_id:
                row = (
                    (
                        await conn.execute(
                            text(
                                """SELECT checkpoint_id, parent_checkpoint_id, checkpoint, metadata
                                   FROM workflow_checkpoints
                                   WHERE thread_id=:t AND checkpoint_ns=:ns AND checkpoint_id=:id"""
                            ),
                            {"t": thread_id, "ns": checkpoint_ns, "id": checkpoint_id},
                        )
                    )
                    .mappings()
                    .first()
                )
            else:
                row = (
                    (
                        await conn.execute(
                            text(
                                """SELECT checkpoint_id, parent_checkpoint_id, checkpoint, metadata
                                   FROM workflow_checkpoints
                                   WHERE thread_id=:t AND checkpoint_ns=:ns
                                   ORDER BY created_at DESC, checkpoint_id DESC
                                   LIMIT 1"""
                            ),
                            {"t": thread_id, "ns": checkpoint_ns},
                        )
                    )
                    .mappings()
                    .first()
                )
            if not row:
                return None

            cid = str(row["checkpoint_id"])
            writes_rows = (
                await conn.execute(
                    text(
                        """SELECT task_id, channel, value
                           FROM workflow_writes
                           WHERE thread_id=:t AND checkpoint_ns=:ns AND checkpoint_id=:id
                           ORDER BY idx"""
                    ),
                    {"t": thread_id, "ns": checkpoint_ns, "id": cid},
                )
            ).mappings()

            pending_writes = [
                (
                    str(w["task_id"]),
                    str(w["channel"]),
                    _decode(self.serde, dict(w["value"])),
                )
                for w in writes_rows
            ]

        parent_id = row["parent_checkpoint_id"]
        parent_config: RunnableConfig | None = (
            {
                "configurable": {
                    "thread_id": thread_id,
                    "checkpoint_ns": checkpoint_ns,
                    "checkpoint_id": str(parent_id),
                }
            }
            if parent_id
            else None
        )
        return CheckpointTuple(
            config={
                "configurable": {
                    "thread_id": thread_id,
                    "checkpoint_ns": checkpoint_ns,
                    "checkpoint_id": cid,
                }
            },
            checkpoint=_decode(self.serde, dict(row["checkpoint"])),
            metadata=dict(row["metadata"]),  # type: ignore[arg-type]
            parent_config=parent_config,
            pending_writes=pending_writes,
        )

    async def alist(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[CheckpointTuple]:
        if not config:
            return
        configurable = config.get("configurable", {})
        thread_id = str(configurable.get("thread_id", ""))
        checkpoint_ns = str(configurable.get("checkpoint_ns", ""))
        async with self.engine.connect() as conn:
            rows = (
                await conn.execute(
                    text(
                        """SELECT checkpoint_id, parent_checkpoint_id, checkpoint, metadata
                           FROM workflow_checkpoints
                           WHERE thread_id=:t AND checkpoint_ns=:ns
                           ORDER BY created_at DESC, checkpoint_id DESC
                           LIMIT :lim"""
                    ),
                    {"t": thread_id, "ns": checkpoint_ns, "lim": limit or 20},
                )
            ).mappings()
            for row in rows:
                cid = str(row["checkpoint_id"])
                yield CheckpointTuple(
                    config={
                        "configurable": {
                            "thread_id": thread_id,
                            "checkpoint_ns": checkpoint_ns,
                            "checkpoint_id": cid,
                        }
                    },
                    checkpoint=_decode(self.serde, dict(row["checkpoint"])),
                    metadata=dict(row["metadata"]),  # type: ignore[arg-type]
                )

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        configurable = config.get("configurable", {})
        thread_id = str(configurable["thread_id"])
        checkpoint_ns = str(configurable.get("checkpoint_ns", ""))
        cid = str(checkpoint["id"])
        parent_id = configurable.get("checkpoint_id")

        async with self.engine.begin() as conn:
            await conn.execute(
                text(
                    """INSERT INTO workflow_checkpoints (
                        thread_id, checkpoint_ns, checkpoint_id, parent_checkpoint_id, checkpoint, metadata
                    ) VALUES (
                        :t, :ns, :id, :parent, CAST(:ckpt AS jsonb), CAST(:meta AS jsonb)
                    ) ON CONFLICT (thread_id, checkpoint_ns, checkpoint_id)
                    DO UPDATE SET checkpoint = EXCLUDED.checkpoint, metadata = EXCLUDED.metadata"""
                ),
                {
                    "t": thread_id,
                    "ns": checkpoint_ns,
                    "id": cid,
                    "parent": str(parent_id) if parent_id else None,
                    "ckpt": json.dumps(_encode(self.serde, checkpoint)),
                    "meta": json.dumps(metadata, default=str),
                },
            )
        return {
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_ns": checkpoint_ns,
                "checkpoint_id": cid,
            }
        }

    async def aput_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        configurable = config.get("configurable", {})
        thread_id = str(configurable["thread_id"])
        checkpoint_ns = str(configurable.get("checkpoint_ns", ""))
        cid = str(configurable["checkpoint_id"])

        async with self.engine.begin() as conn:
            for idx, (channel, value) in enumerate(writes):
                await conn.execute(
                    text(
                        """INSERT INTO workflow_writes (
                            thread_id, checkpoint_ns, checkpoint_id, task_id, idx, channel, value
                        ) VALUES (
                            :t, :ns, :id, :task, :idx, :ch, CAST(:val AS jsonb)
                        ) ON CONFLICT (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
                        DO NOTHING"""
                    ),
                    {
                        "t": thread_id,
                        "ns": checkpoint_ns,
                        "id": cid,
                        "task": task_id,
                        "idx": idx,
                        "ch": channel,
                        "val": json.dumps(_encode(self.serde, value)),
                    },
                )

    def get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        raise NotImplementedError("Use async checkpoint methods")

    def list(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> Iterator[CheckpointTuple]:
        raise NotImplementedError("Use async checkpoint methods")

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        raise NotImplementedError("Use async checkpoint methods")

    def put_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        raise NotImplementedError("Use async checkpoint methods")
