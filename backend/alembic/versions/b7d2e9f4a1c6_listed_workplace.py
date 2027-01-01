"""The careers site's own field for where a job is done.

`jobs.workplace_type` comes from the posting's words when they say it, and
`listed_workplace_type` keeps what the careers site's field said, so a posting
can be read again. Empty means `workplace_type` is that field, unread: the
`workplaces_backfill` step reads stored postings in batches after the update.

Going back puts the site's field back where the posting's words replaced it.
"""

import sqlalchemy as sa

from alembic import op

revision = "b7d2e9f4a1c6"
down_revision = "a94e7c2b5d13"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("listed_workplace_type", sa.String(16), nullable=True))


def downgrade() -> None:
    op.execute(
        "UPDATE jobs SET workplace_type = listed_workplace_type "
        "WHERE listed_workplace_type IS NOT NULL AND listed_workplace_type <> workplace_type"
    )
    op.drop_column("jobs", "listed_workplace_type")
    # The note of the reader that read them, or an update after this would take
    # the postings as read.
    op.execute("UPDATE app_settings SET value = value - 'workplaces' WHERE key = 'jobs_classified_with'")
