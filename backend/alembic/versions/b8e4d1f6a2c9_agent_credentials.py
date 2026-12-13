"""Each assistant app holds a credential: only its secret's hash is kept."""

import sqlalchemy as sa

from alembic import op

revision = "b8e4d1f6a2c9"
down_revision = "a3f7c2e9b1d4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "agent_credentials",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("workspace_id", sa.String(64), nullable=False),
        sa.Column("app", sa.String(32), nullable=False),
        sa.Column("secret_hash", sa.String(64), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("registered_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("allowed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("state IN ('active', 'pending', 'revoked')", name="ck_agent_credential_state"),
        sa.CheckConstraint("secret_hash ~ '^[0-9a-f]{64}$'", name="ck_agent_credential_hash"),
        sa.CheckConstraint("id ~ '^[0-9a-f]{32}$'", name="ck_agent_credential_id"),
    )
    op.create_index(
        "uq_agent_credential_live", "agent_credentials", ["workspace_id", "app", "state"],
        unique=True, postgresql_where=sa.text("state IN ('active', 'pending')"),
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("LOCK TABLE agent_credentials IN ACCESS EXCLUSIVE MODE"))
    if bind.scalar(sa.text("SELECT EXISTS (SELECT 1 FROM agent_credentials)")):
        raise RuntimeError("Assistant credentials would be lost; every connected app would need connecting again.")
    op.drop_table("agent_credentials")
