"""An assistant's notes on the CV it makes for a role.

`pursuit_cv_notes` holds one set per pursuit: the open questions, what the
person told the assistant, how each thing the posting asks stands in the CV, and
the score of the CV it is about beside that of the person's usual one.

Going back drops the notes, so it is refused while any are kept.
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "a94e7c2b5d13"
down_revision = "d18c4f70a6be"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pursuit_cv_notes",
        sa.Column("pursuit_id", sa.Integer(), sa.ForeignKey("pursuits.id", ondelete="CASCADE"),
                  primary_key=True, autoincrement=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("about_draft", sa.Boolean(), nullable=False),
        sa.Column("document_id", sa.Integer(), sa.ForeignKey("pursuit_documents.id", ondelete="SET NULL"), nullable=True),
        sa.Column("open_questions", postgresql.JSONB(), nullable=False),
        sa.Column("told", postgresql.JSONB(), nullable=False),
        sa.Column("points", postgresql.JSONB(), nullable=False),
        sa.Column("score", sa.Integer(), nullable=True),
        sa.Column("usual_score", sa.Integer(), nullable=True),
        sa.Column("quotes_checked", sa.Boolean(), nullable=False),
        sa.Column("saved_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("revision >= 1", name="ck_pursuit_cv_notes_revision"),
        sa.CheckConstraint("score BETWEEN 0 AND 100 AND score % 5 = 0", name="ck_pursuit_cv_notes_score"),
        sa.CheckConstraint("usual_score BETWEEN 0 AND 100 AND usual_score % 5 = 0", name="ck_pursuit_cv_notes_usual_score"),
        sa.CheckConstraint("about_draft OR (document_id IS NULL AND score IS NULL)", name="ck_pursuit_cv_notes_about"),
    )
    op.create_index("ix_pursuit_cv_notes_document_id", "pursuit_cv_notes", ["document_id"])


def downgrade() -> None:
    kept = op.get_bind().scalar(sa.text("SELECT count(*) FROM pursuit_cv_notes"))
    if kept:
        raise RuntimeError(f"{kept} roles hold an assistant's notes on their CV, which going back would delete")
    op.drop_index("ix_pursuit_cv_notes_document_id", table_name="pursuit_cv_notes")
    op.drop_table("pursuit_cv_notes")
