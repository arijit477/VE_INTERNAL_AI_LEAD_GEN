"""Phase 7 versioned scorecards and structured reports."""

from alembic import op

revision = "006_scorecards_reports"
down_revision = "005_workflow_checkpoints"


def upgrade() -> None:
    statements = (
        """CREATE TABLE scorecards (
            id uuid PRIMARY KEY,
            job_id uuid NOT NULL REFERENCES research_jobs,
            company_id uuid NOT NULL REFERENCES companies,
            version int NOT NULL,
            scoring_version text NOT NULL,
            verification_score real,
            risk_score real,
            opportunity_score real,
            coverage_ratio real NOT NULL,
            routing text NOT NULL CHECK (
                routing IN ('escalation','review','priority_lead','normal_qualification')
            ),
            rationale jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (company_id, version)
        )""",
        "CREATE INDEX scorecards_job_idx ON scorecards(job_id)",
        """CREATE TABLE reports (
            id uuid PRIMARY KEY,
            job_id uuid NOT NULL REFERENCES research_jobs,
            company_id uuid NOT NULL REFERENCES companies,
            scorecard_id uuid NOT NULL REFERENCES scorecards,
            version int NOT NULL,
            report_version text NOT NULL,
            payload jsonb NOT NULL,
            markdown text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (company_id, version)
        )""",
        "CREATE INDEX reports_job_idx ON reports(job_id)",
    )
    for statement in statements:
        op.execute(statement)


def downgrade() -> None:
    op.drop_table("reports")
    op.drop_table("scorecards")
