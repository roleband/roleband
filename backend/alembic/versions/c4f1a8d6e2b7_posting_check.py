"""What asking a posting's own provider about it came to, per posting."""

import sqlalchemy as sa

from alembic import op

revision = "c4f1a8d6e2b7"
down_revision = "b3e7d2a9c4f1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "posting_check",
        sa.Column("job_id", sa.Integer(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("liveness", sa.String(16), nullable=False),
        sa.Column("evidence", sa.String(32), nullable=False),
        sa.Column("gone_streak", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("gone_since", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failures", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("next_due_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("liveness IN ('listed', 'gone', 'unknown')", name="ck_posting_check_liveness"),
        sa.CheckConstraint("gone_streak >= 0", name="ck_posting_check_gone_streak"),
        sa.CheckConstraint("failures >= 0", name="ck_posting_check_failures"),
        sa.CheckConstraint("(gone_since IS NULL) = (gone_streak = 0)", name="ck_posting_check_gone_since"),
    )
    op.create_index("ix_posting_check_provider", "posting_check", ["provider"])
    op.create_index("ix_posting_check_checked_at", "posting_check", ["checked_at"])
    op.create_index("ix_posting_check_next_due_at", "posting_check", ["next_due_at"])


def downgrade() -> None:
    # Dropping the table loses the answers the sweep has gathered, and with
    # them every streak a closing would rest on. They are re-askable: each row
    # is one provider answer about a posting that is still in the queue, so a
    # later pass asks again. No guard, for that reason alone.
    op.drop_table("posting_check")
