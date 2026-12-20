"""A pursuit event is stamped when it is inserted, not when its transaction began.

`now()` is the start of the transaction. A write that began before another
took and released the role's lock stamped its events earlier than events that
were committed before them, so a return could read as older than the removal
it answers. `clock_timestamp()` runs at the insert, which every writer reaches
only after taking the role's lock.

Only the default changes: rows already stored keep their stamps, and readers
order a role's events by `id`, which was assigned at the insert, so the rows
written before this revision read in their commit order too.
"""

from alembic import op

revision = "c41f7a2b9e06"
down_revision = "8ed9653dea68"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE pursuit_events ALTER COLUMN created_at SET DEFAULT clock_timestamp()")


def downgrade() -> None:
    op.execute("ALTER TABLE pursuit_events ALTER COLUMN created_at SET DEFAULT now()")
