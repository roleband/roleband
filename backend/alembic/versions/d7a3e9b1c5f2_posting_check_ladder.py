"""Where a posting stands on the closed ladder: escalated, settled, withheld."""

import sqlalchemy as sa

from alembic import op

revision = "d7a3e9b1c5f2"
down_revision = "c4f1a8d6e2b7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("posting_check", sa.Column("escalated_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("posting_check", sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("posting_check", sa.Column("settled_as", sa.String(8), nullable=True))
    op.add_column("posting_check", sa.Column("withheld_since", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        "ck_posting_check_settled", "posting_check", "(settled_at IS NULL) = (settled_as IS NULL)"
    )
    op.create_check_constraint(
        "ck_posting_check_settled_as",
        "posting_check",
        "settled_as IS NULL OR settled_as IN ('closed', 'agreed', 'lapsed')",
    )


def downgrade() -> None:
    # The columns hold where each posting stood on the ladder, which every
    # sweep derives again from the provider's answers and the posting's own
    # state, so dropping them loses nothing a later pass cannot rebuild.
    op.drop_constraint("ck_posting_check_settled_as", "posting_check", type_="check")
    op.drop_constraint("ck_posting_check_settled", "posting_check", type_="check")
    op.drop_column("posting_check", "withheld_since")
    op.drop_column("posting_check", "settled_as")
    op.drop_column("posting_check", "settled_at")
    op.drop_column("posting_check", "escalated_at")
