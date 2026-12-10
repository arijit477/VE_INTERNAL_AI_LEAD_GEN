"""Phase 9 signed CRM sandbox callback outbox."""

from alembic import op

revision = "007_crm_sandbox_outbox"
down_revision = "006_scorecards_reports"


def upgrade() -> None:
    statements = (
        """CREATE TABLE crm_outbox (
            id uuid PRIMARY KEY,
            job_id uuid NOT NULL REFERENCES research_jobs,
            lead_id uuid NOT NULL REFERENCES leads,
            company_id uuid NOT NULL REFERENCES companies,
            crm_external_id text,
            report_id uuid NOT NULL REFERENCES reports,
            payload jsonb NOT NULL,
            signature char(64) NOT NULL,
            status text NOT NULL CHECK (
                status IN ('pending','sandbox_held','delivered','failed','blocked')
            ),
            attempts int NOT NULL DEFAULT 0,
            last_error text,
            delivered_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (job_id, report_id)
        )""",
        "CREATE INDEX crm_outbox_status_idx ON crm_outbox(status, created_at)",
    )
    for statement in statements:
        op.execute(statement)


def downgrade() -> None:
    op.drop_table("crm_outbox")
