"""Phase 4 evidence, registry records, company aliases and agent runs."""

from alembic import op

revision = "003_website_registry"
down_revision = "002_providers"


def upgrade() -> None:
    statements = (
        """CREATE TABLE company_aliases (
            id uuid PRIMARY KEY,
            company_id uuid NOT NULL REFERENCES companies,
            alias text NOT NULL,
            normalized_alias text NOT NULL,
            source_type text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (company_id, normalized_alias, source_type)
        )""",
        "CREATE INDEX company_aliases_company_idx ON company_aliases(company_id)",
        """CREATE TABLE evidence (
            id uuid PRIMARY KEY,
            job_id uuid NOT NULL REFERENCES research_jobs,
            company_id uuid NOT NULL REFERENCES companies,
            provider text NOT NULL,
            source_url text NOT NULL,
            final_url text NOT NULL,
            source_type text NOT NULL,
            title text NOT NULL,
            retrieval_time timestamptz NOT NULL,
            publication_time timestamptz,
            content_hash char(64) NOT NULL,
            bounded_excerpt text NOT NULL,
            structured_fields jsonb NOT NULL DEFAULT '{}'::jsonb,
            entity_match_confidence real CHECK (
                entity_match_confidence IS NULL
                OR (entity_match_confidence >= 0 AND entity_match_confidence <= 1)
            ),
            quality text NOT NULL CHECK (quality IN ('high','medium','low','unknown')),
            access_status text NOT NULL,
            expiry timestamptz,
            created_at timestamptz NOT NULL DEFAULT now()
        )""",
        "CREATE INDEX evidence_job_idx ON evidence(job_id)",
        "CREATE INDEX evidence_company_type_idx ON evidence(company_id, source_type)",
        "CREATE INDEX evidence_hash_idx ON evidence(content_hash)",
        """CREATE TABLE registry_records (
            id uuid PRIMARY KEY,
            job_id uuid NOT NULL REFERENCES research_jobs,
            company_id uuid NOT NULL REFERENCES companies,
            provider text NOT NULL,
            country text,
            outcome text NOT NULL CHECK (
                outcome IN ('FOUND','NOT_FOUND','AMBIGUOUS','UNAVAILABLE','UNSUPPORTED','RATE_LIMITED')
            ),
            registration_number text,
            legal_name text,
            status text,
            incorporation_date text,
            registered_address text,
            officers jsonb NOT NULL DEFAULT '[]'::jsonb,
            warnings jsonb NOT NULL DEFAULT '[]'::jsonb,
            source_url text,
            retrieved_at timestamptz NOT NULL,
            match_confidence real NOT NULL DEFAULT 0.0 CHECK (
                match_confidence >= 0 AND match_confidence <= 1
            ),
            match_reasons jsonb NOT NULL DEFAULT '[]'::jsonb,
            raw_summary jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at timestamptz NOT NULL DEFAULT now()
        )""",
        "CREATE INDEX registry_records_job_idx ON registry_records(job_id)",
        "CREATE INDEX registry_records_company_idx ON registry_records(company_id, provider)",
        """CREATE TABLE agent_runs (
            id uuid PRIMARY KEY,
            job_id uuid NOT NULL REFERENCES research_jobs,
            agent_name text NOT NULL,
            status text NOT NULL CHECK (status IN ('completed','partial','failed','skipped')),
            output jsonb NOT NULL DEFAULT '{}'::jsonb,
            started_at timestamptz NOT NULL DEFAULT now(),
            completed_at timestamptz
        )""",
        "CREATE INDEX agent_runs_job_idx ON agent_runs(job_id, agent_name)",
    )
    for statement in statements:
        op.execute(statement)


def downgrade() -> None:
    for table in ("agent_runs", "registry_records", "evidence", "company_aliases"):
        op.drop_table(table)
