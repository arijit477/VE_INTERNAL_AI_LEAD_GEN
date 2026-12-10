"""Phase 6 LangGraph checkpoints and research job lifecycle tracking."""

from alembic import op

revision = "005_workflow_checkpoints"
down_revision = "004_claims_risk_opportunities"


def upgrade() -> None:
    statements = (
        """ALTER TABLE research_jobs
           ADD COLUMN IF NOT EXISTS retry_count int NOT NULL DEFAULT 0,
           ADD COLUMN IF NOT EXISTS cancelled_at timestamptz,
           ADD COLUMN IF NOT EXISTS completed_at timestamptz,
           ADD COLUMN IF NOT EXISTS last_error text""",
        """CREATE TABLE workflow_checkpoints (
            thread_id text NOT NULL,
            checkpoint_ns text NOT NULL DEFAULT '',
            checkpoint_id text NOT NULL,
            parent_checkpoint_id text,
            checkpoint jsonb NOT NULL,
            metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id)
        )""",
        """CREATE TABLE workflow_writes (
            thread_id text NOT NULL,
            checkpoint_ns text NOT NULL DEFAULT '',
            checkpoint_id text NOT NULL,
            task_id text NOT NULL,
            idx int NOT NULL,
            channel text NOT NULL,
            value jsonb NOT NULL,
            PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
        )""",
    )
    for statement in statements:
        op.execute(statement)


def downgrade() -> None:
    op.drop_table("workflow_writes")
    op.drop_table("workflow_checkpoints")
    op.execute(
        """ALTER TABLE research_jobs
           DROP COLUMN IF EXISTS last_error,
           DROP COLUMN IF EXISTS completed_at,
           DROP COLUMN IF EXISTS cancelled_at,
           DROP COLUMN IF EXISTS retry_count"""
    )
