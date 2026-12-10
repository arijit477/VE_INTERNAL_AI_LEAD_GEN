"""Durable source cache, credit ledger, rate limits and telemetry."""

from alembic import op

revision = "002_providers"
down_revision = "001_ingestion"


def upgrade() -> None:
    for statement in (
        """CREATE TABLE source_fetches (
            company_id uuid REFERENCES companies NOT NULL, provider text NOT NULL, key_hash char(64) NOT NULL,
            payload jsonb, expires_at timestamptz, lease uuid, lease_until timestamptz,
            PRIMARY KEY(company_id,provider,key_hash))""",
        """CREATE TABLE quota_reservations (
            id uuid PRIMARY KEY, provider text NOT NULL, job_id uuid NOT NULL REFERENCES research_jobs,
            company_id uuid NOT NULL REFERENCES companies, reserved int NOT NULL CHECK(reserved>0),
            charged int CHECK(charged>=0), month date NOT NULL, created_at timestamptz NOT NULL DEFAULT now())""",
        "CREATE INDEX quota_month_idx ON quota_reservations(provider,month)",
        "CREATE INDEX quota_job_idx ON quota_reservations(provider,job_id)",
        "CREATE INDEX quota_company_idx ON quota_reservations(provider,company_id,month)",
        """CREATE TABLE provider_usage_logs (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, job_id uuid NOT NULL REFERENCES research_jobs,
            provider text NOT NULL, outcome text NOT NULL, cache_hit boolean NOT NULL DEFAULT false,
            elapsed_ms int NOT NULL, created_at timestamptz NOT NULL DEFAULT now())""",
        "CREATE INDEX usage_provider_date_idx ON provider_usage_logs(provider,created_at)",
        "CREATE INDEX usage_job_idx ON provider_usage_logs(job_id)",
        """CREATE TABLE provider_health (provider text PRIMARY KEY, failures int NOT NULL DEFAULT 0,
            retry_at timestamptz)""",
        """CREATE TABLE provider_host_limits(host text PRIMARY KEY, last_slot timestamptz NOT NULL)""",
    ):
        op.execute(statement)


def downgrade() -> None:
    for table in (
        "provider_host_limits",
        "provider_health",
        "provider_usage_logs",
        "quota_reservations",
        "source_fetches",
    ):
        op.drop_table(table)
