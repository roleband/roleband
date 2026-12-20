"""A pursuit event is stamped when it is inserted, not when its transaction began.

`now()` is the start of the transaction, and a write can begin before another
takes and releases the role's lock. `clock_timestamp()` runs at the insert,
which every writer reaches only after taking the role's lock, so stamps follow
the commits.

Only the default changes: rows already stored keep their stamps. A role's
events read in `id` order, assigned at the insert, so a stored row whose stamp
disagrees with its id still reads in its commit order.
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
