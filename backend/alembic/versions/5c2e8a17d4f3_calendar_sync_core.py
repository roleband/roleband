"""Interview rounds follow the person's calendar: `pursuit_proposals`,
`calendar_accounts` and `calendar_event_links`.

Three new tables; no existing row is rewritten.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "5c2e8a17d4f3"
down_revision = "d0b93054fb42"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pursuit_proposals",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("pursuit_id", sa.Integer(), sa.ForeignKey("pursuits.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "interview_id", sa.Integer(), sa.ForeignKey("pursuit_interviews.id", ondelete="CASCADE"), nullable=True
        ),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("fields", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("actor", sa.String(16), nullable=False),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("source_ref", sa.String(1024), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default=sa.text("'pending'")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("kind IN ('round_add','round_date','round_cancel')", name="ck_pursuit_proposal_kind"),
        sa.CheckConstraint("(kind = 'round_add') = (interview_id IS NULL)", name="ck_pursuit_proposal_round"),
        sa.CheckConstraint("actor IN ('agent','calendar')", name="ck_pursuit_proposal_actor"),
        sa.CheckConstraint("source IN ('mail','calendar')", name="ck_pursuit_proposal_source"),
        sa.CheckConstraint("status IN ('pending','accepted','dismissed','withdrawn')", name="ck_pursuit_proposal_status"),
        sa.CheckConstraint("(status = 'pending') = (resolved_at IS NULL)", name="ck_pursuit_proposal_resolved"),
        sa.CheckConstraint("jsonb_typeof(fields) = 'object'", name="ck_pursuit_proposal_fields"),
        sa.UniqueConstraint("pursuit_id", "source", "source_ref", "kind", name="uq_pursuit_proposal_source"),
    )
    op.create_index("ix_pursuit_proposals_pursuit_id", "pursuit_proposals", ["pursuit_id"])
    op.create_index("ix_pursuit_proposals_interview_id", "pursuit_proposals", ["interview_id"])

    op.create_table(
        "calendar_accounts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("account", sa.String(255), nullable=False),
        sa.Column("calendar_ref", sa.String(512), nullable=False),
        sa.Column("calendar_name", sa.String(255), nullable=False),
        sa.Column("read_others", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("cursor", sa.Text(), nullable=True),
        sa.Column("credential", sa.Text(), nullable=True),
        sa.Column("state", sa.String(16), nullable=False, server_default=sa.text("'connected'")),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "provider IN ('macos','google','microsoft','caldav')", name="ck_calendar_account_provider"
        ),
        sa.CheckConstraint("state IN ('connected','paused','needs_consent')", name="ck_calendar_account_state"),
        sa.UniqueConstraint("provider", "account", "calendar_ref", name="uq_calendar_account_calendar"),
    )

    op.create_table(
        "calendar_event_links",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "account_id", sa.Integer(), sa.ForeignKey("calendar_accounts.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "interview_id", sa.Integer(), sa.ForeignKey("pursuit_interviews.id", ondelete="SET NULL"), nullable=True
        ),
        sa.Column("event_ref", sa.String(512), nullable=True),
        sa.Column("uid", sa.String(255), nullable=True),
        sa.Column("owned", sa.Boolean(), nullable=False),
        sa.Column("version", sa.String(255), nullable=True),
        sa.Column("synced", postgresql.JSONB(), nullable=False),
        sa.Column("pending", postgresql.JSONB(), nullable=True),
        sa.Column("seen_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("jsonb_typeof(synced) = 'object'", name="ck_calendar_event_link_synced"),
        sa.CheckConstraint(
            "pending IS NULL OR jsonb_typeof(pending) = 'object'", name="ck_calendar_event_link_pending"
        ),
        sa.CheckConstraint("event_ref IS NOT NULL OR pending IS NOT NULL", name="ck_calendar_event_link_event"),
        sa.UniqueConstraint("account_id", "event_ref", name="uq_calendar_event_link_event"),
        sa.UniqueConstraint("account_id", "uid", name="uq_calendar_event_link_uid"),
        sa.UniqueConstraint("account_id", "interview_id", name="uq_calendar_event_link_round"),
    )
    op.create_index("ix_calendar_event_links_account_id", "calendar_event_links", ["account_id"])
    op.create_index("ix_calendar_event_links_interview_id", "calendar_event_links", ["interview_id"])


def downgrade() -> None:
    # Refuses while a proposal or a connected calendar would be lost: the
    # earlier schema has nowhere to keep either.
    bind = op.get_bind()
    for table in ("pursuit_proposals", "calendar_accounts"):
        held = bind.execute(sa.text(f"SELECT count(*) FROM {table}")).scalar()
        if held:
            raise RuntimeError(f"refusing to downgrade: {table} holds {held} rows the earlier schema cannot keep")
    op.drop_table("calendar_event_links")
    op.drop_table("calendar_accounts")
    op.drop_table("pursuit_proposals")
