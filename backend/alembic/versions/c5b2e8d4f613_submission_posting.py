"""The posting as it read when an application was recorded as sent.

Each `pursuit_submissions` row takes the posting's title, text and sections as
the engine held them when the send was recorded. A row from before keeps none:
the job's text now may not be what the person applied to, so nothing is filled
in.

Going back drops the copies, which nothing could make again, so it is refused
while any are kept.
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "c5b2e8d4f613"
down_revision = "b7d2e9f4a1c6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pursuit_submissions", sa.Column("posting_title", sa.Text(), nullable=True))
    op.add_column("pursuit_submissions", sa.Column("posting_text", sa.Text(), nullable=True))
    op.add_column("pursuit_submissions", sa.Column("posting_sections", postgresql.JSONB(), nullable=True))
    op.create_check_constraint(
        "ck_pursuit_submission_posting", "pursuit_submissions",
        "(posting_title IS NULL) = (posting_sections IS NULL) AND (posting_title IS NOT NULL OR posting_text IS NULL)",
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("LOCK TABLE pursuit_submissions IN ACCESS EXCLUSIVE MODE"))
    kept = bind.scalar(sa.text("SELECT count(*) FROM pursuit_submissions WHERE posting_title IS NOT NULL"))
    if kept:
        raise RuntimeError(
            f"{kept} applications hold the posting as it read when they were recorded as sent, "
            "which going back would delete"
        )
    op.drop_constraint("ck_pursuit_submission_posting", "pursuit_submissions", type_="check")
    op.drop_column("pursuit_submissions", "posting_sections")
    op.drop_column("pursuit_submissions", "posting_text")
    op.drop_column("pursuit_submissions", "posting_title")
