"""Stated pay is exact to the cent.

The two amounts of a posting's stated band become decimals. As whole numbers
they cut "$30.91 an hour" to $30, which is $1,900 less over a full-time year.

The type change rewrites `jobs` once, in the migration's own transaction: it
finishes or leaves the table as it was, and every stored amount keeps its value.
The cents a stored band lost are read back from the band's own quote by the
`pay_periods` pass (`disclosed_comp.correct_pay_periods`), in batches.

Going back drops the cents again; no whole amount changes.
"""

import sqlalchemy as sa

from alembic import op

revision = "b3e7d5a9c1f4"
down_revision = "c41f7a2b9e06"
branch_labels = None
depends_on = None

COLUMNS = ("disclosed_base_min", "disclosed_base_max")


def _change(new: sa.types.TypeEngine, using: str) -> None:
    # One statement for both columns, so the table is rewritten once.
    kind = new.compile(op.get_bind().dialect)
    op.execute("ALTER TABLE jobs " + ", ".join(
        f"ALTER COLUMN {column} TYPE {kind} USING {using.format(column)}" for column in COLUMNS
    ))


def upgrade() -> None:
    _change(sa.Numeric(14, 2), "{}")


def downgrade() -> None:
    _change(sa.BigInteger(), "trunc({})")
