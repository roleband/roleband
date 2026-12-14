"""A role's CV or letter names the reading of the person's background it was made from.

`pursuit_documents.background_version` is the version of the reading that
stood when the person kept the file. A file kept before this names none: what
stood then is not known, so it is not guessed.
"""

import sqlalchemy as sa

from alembic import op

revision = "c71d0e5a9f38"
down_revision = "b8e4d1f6a2c9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pursuit_documents", sa.Column("background_version", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "pursuit_documents_background_version_fkey", "pursuit_documents", "candidate_background",
        ["background_version"], ["version"], ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("pursuit_documents_background_version_fkey", "pursuit_documents", type_="foreignkey")
    op.drop_column("pursuit_documents", "background_version")
