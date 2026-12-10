"""Phase 2 identity, intake and durable delivery."""

from alembic import op

revision = "001_ingestion"
down_revision = None


def upgrade() -> None:
    statements = [
        """CREATE TABLE users (
            id uuid PRIMARY KEY, username text NOT NULL UNIQUE,
            role text NOT NULL CHECK (role IN ('admin','analyst','sales','read-only')),
            token_hash char(64) UNIQUE NOT NULL, active boolean NOT NULL DEFAULT true,
            created_at timestamptz NOT NULL DEFAULT now())""",
        """CREATE TABLE companies (
            id uuid PRIMARY KEY, name text NOT NULL, normalized_name text NOT NULL,
            domain text, country text, created_at timestamptz NOT NULL DEFAULT now())""",
        """CREATE UNIQUE INDEX company_candidate_idx ON companies
           (normalized_name, domain, COALESCE(country,'')) WHERE domain IS NOT NULL""",
        """CREATE TABLE leads (
            id uuid PRIMARY KEY, company_id uuid NOT NULL REFERENCES companies,
            company_name text NOT NULL, website text, business_email text, country text,
            registration_number text, inquiry_summary text, crm_external_id text,
            source text NOT NULL CHECK (source IN ('manual','crm')),
            received_at timestamptz NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
            created_by uuid REFERENCES users, intake_scope text NOT NULL,
            intake_key text NOT NULL, payload_hash char(64) NOT NULL,
            UNIQUE (intake_scope, intake_key))""",
        "CREATE INDEX leads_company_idx ON leads(company_id)",
        "CREATE INDEX leads_created_idx ON leads(created_at DESC,id DESC)",
        """CREATE TABLE research_jobs (
            id uuid PRIMARY KEY, lead_id uuid UNIQUE NOT NULL REFERENCES leads,
            status text NOT NULL CHECK (status IN ('RECEIVED','QUEUED','RESOLVING','RESEARCHING',
            'VERIFYING','SCORING','REPORTING','COMPLETED','PARTIAL','NEEDS_REVIEW','FAILED','CANCELLED')),
            created_at timestamptz NOT NULL DEFAULT now(), accepted_at timestamptz)""",
        """CREATE TABLE research_events (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, job_id uuid NOT NULL REFERENCES research_jobs,
            kind text NOT NULL, message text NOT NULL, created_at timestamptz NOT NULL DEFAULT clock_timestamp())""",
        "CREATE INDEX events_job_idx ON research_events(job_id,id)",
        """CREATE TABLE outbox_events (
            job_id uuid PRIMARY KEY REFERENCES research_jobs, attempts integer NOT NULL DEFAULT 0,
            next_attempt_at timestamptz NOT NULL DEFAULT now(), delivered_at timestamptz)""",
        "CREATE INDEX pending_outbox_idx ON outbox_events(next_attempt_at) WHERE delivered_at IS NULL",
        """CREATE TABLE webhook_receipts (
            event_id uuid PRIMARY KEY, received_at timestamptz NOT NULL DEFAULT now())""",
    ]
    for statement in statements:
        op.execute(statement)


def downgrade() -> None:
    for table in (
        "webhook_receipts",
        "outbox_events",
        "research_events",
        "research_jobs",
        "leads",
        "companies",
        "users",
    ):
        op.drop_table(table)
