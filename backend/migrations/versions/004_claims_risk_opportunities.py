"""Phase 5 claims, risk flags, VE service catalogue and opportunities."""

from alembic import op

revision = "004_claims_risk_opportunities"
down_revision = "003_website_registry"


def upgrade() -> None:
    statements = (
        """CREATE TABLE claims (
            id uuid PRIMARY KEY,
            job_id uuid NOT NULL REFERENCES research_jobs,
            company_id uuid NOT NULL REFERENCES companies,
            subject_entity text NOT NULL,
            field text NOT NULL,
            normalized_value text,
            original_value text,
            status text NOT NULL CHECK (
                status IN (
                    'verified','corroborated','self_reported',
                    'inferred','conflicting','unverified','source_unavailable'
                )
            ),
            rationale text NOT NULL,
            extraction_model text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        )""",
        "CREATE INDEX claims_job_idx ON claims(job_id)",
        """CREATE TABLE claim_evidence (
            claim_id uuid NOT NULL REFERENCES claims ON DELETE CASCADE,
            evidence_id uuid NOT NULL REFERENCES evidence ON DELETE CASCADE,
            relation text NOT NULL CHECK (relation IN ('support','contradict')),
            PRIMARY KEY (claim_id, evidence_id, relation)
        )""",
        """CREATE TABLE risk_flags (
            id uuid PRIMARY KEY,
            job_id uuid NOT NULL REFERENCES research_jobs,
            company_id uuid NOT NULL REFERENCES companies,
            rule_id text NOT NULL,
            rule_version text NOT NULL,
            severity text NOT NULL CHECK (severity IN ('critical','high','medium','low','info')),
            title text NOT NULL,
            explanation text NOT NULL,
            evidence_ids jsonb NOT NULL DEFAULT '[]'::jsonb,
            observed_at timestamptz NOT NULL,
            remediation text NOT NULL,
            escalate boolean NOT NULL DEFAULT false,
            resolution_status text NOT NULL DEFAULT 'open'
                CHECK (resolution_status IN ('open','resolved','dismissed')),
            created_at timestamptz NOT NULL DEFAULT now()
        )""",
        "CREATE INDEX risk_flags_job_idx ON risk_flags(job_id)",
        """CREATE TABLE service_catalogue (
            slug text PRIMARY KEY,
            name text NOT NULL,
            description text NOT NULL,
            keywords jsonb NOT NULL DEFAULT '[]'::jsonb,
            active boolean NOT NULL DEFAULT true
        )""",
        """CREATE TABLE opportunities (
            id uuid PRIMARY KEY,
            job_id uuid NOT NULL REFERENCES research_jobs,
            company_id uuid NOT NULL REFERENCES companies,
            service_slug text NOT NULL REFERENCES service_catalogue(slug),
            service_name text NOT NULL,
            priority text NOT NULL CHECK (priority IN ('high','medium','low')),
            is_explicit_need boolean NOT NULL DEFAULT false,
            rationale text NOT NULL,
            discovery_questions jsonb NOT NULL DEFAULT '[]'::jsonb,
            evidence_ids jsonb NOT NULL DEFAULT '[]'::jsonb,
            uncertainty text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        )""",
        "CREATE INDEX opportunities_job_idx ON opportunities(job_id)",
        """INSERT INTO service_catalogue (slug, name, description, keywords) VALUES
            ('dedicated-developers', 'Dedicated Developers', 'Full-time embedded software engineers', '["software","engineering","developer","backend","frontend","fullstack"]'::jsonb),
            ('staff-augmentation', 'Staff Augmentation', 'Flexible technical talent scaling', '["hiring","scaling","team","staff","augmentation","capacity"]'::jsonb),
            ('ai-agents-chatbots', 'AI Agents & Chatbots', 'Conversational AI and autonomous agent workflows', '["ai","agent","chatbot","llm","assistant","support"]'::jsonb),
            ('rag-document-automation', 'RAG & Document Automation', 'Knowledge retrieval and document processing pipelines', '["rag","document","pdf","ocr","knowledge","search","compliance"]'::jsonb),
            ('web-mobile-development', 'Web & Mobile Development', 'Modern web applications and iOS/Android apps', '["web","mobile","react","ios","android","portal","ecommerce"]'::jsonb),
            ('qa-testing', 'QA & Test Automation', 'Automated testing, reliability and QA engineering', '["qa","testing","automation","playwright","selenium","quality"]'::jsonb),
            ('cloud-devops', 'Cloud & DevOps', 'Cloud infrastructure, CI/CD, Kubernetes and SRE', '["cloud","aws","gcp","azure","devops","kubernetes","docker"]'::jsonb),
            ('analytics-bi', 'Analytics & BI', 'Business intelligence dashboards and reporting', '["analytics","bi","dashboard","reporting","tableau","powerbi"]'::jsonb),
            ('data-engineering', 'Data Engineering', 'ETL/ELT pipelines, warehousing and data platforms', '["data","etl","elt","warehouse","spark","bigquery","snowflake"]'::jsonb),
            ('rpa', 'Robotic Process Automation', 'Workflow and back-office process automation', '["rpa","automation","workflow","erp","invoice","backoffice"]'::jsonb),
            ('virtual-assistants', 'Virtual Assistants', 'Dedicated remote operations and admin support', '["assistant","operations","admin","scheduling","crm","back-office"]'::jsonb)
        ON CONFLICT (slug) DO NOTHING""",
    )
    for statement in statements:
        op.execute(statement)


def downgrade() -> None:
    for table in (
        "opportunities",
        "service_catalogue",
        "risk_flags",
        "claim_evidence",
        "claims",
    ):
        op.drop_table(table)
