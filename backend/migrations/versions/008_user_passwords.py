"""Phase 11 traditional username/password auth support."""

from alembic import op

revision = "008_user_passwords"
down_revision = "007_crm_sandbox_outbox"


def upgrade() -> None:
    op.execute(
        """ALTER TABLE users
           ADD COLUMN IF NOT EXISTS password_hash text,
           ADD COLUMN IF NOT EXISTS last_login_at timestamptz"""
    )


def downgrade() -> None:
    op.execute(
        """ALTER TABLE users
           DROP COLUMN IF EXISTS last_login_at,
           DROP COLUMN IF EXISTS password_hash"""
    )
