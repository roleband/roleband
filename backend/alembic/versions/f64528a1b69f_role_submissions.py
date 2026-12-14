"""A role keeps a cover letter beside its CV, and every copy it sent.

Each application sent is a `pursuit_submissions` row; the CV and letter that
went with it are `pursuit_documents` rows that name it. A document naming no
submission is the role's draft of its kind. A CV kept before this was either
ready to send, and stays the role's draft, or sent, and becomes the one CV of
a submission dated the day it went.
"""

import sqlalchemy as sa

from alembic import op

revision = "f64528a1b69f"
down_revision = "a3f7c2e9b1d4"
branch_labels = None
depends_on = None

#: One submission per sent CV, dated the day it went. Before this revision a
#: role holds at most one CV, so a role has at most one sent CV to carry.
SUBMIT_SENT_CVS = sa.text("""
    INSERT INTO pursuit_submissions (pursuit_id, sent_at)
    SELECT pursuit_id, sent_at FROM pursuit_documents WHERE sent_at IS NOT NULL
""")
LINK_SENT_CVS = sa.text("""
    UPDATE pursuit_documents d SET submission_id = s.id
    FROM pursuit_submissions s
    WHERE d.sent_at IS NOT NULL AND s.pursuit_id = d.pursuit_id
""")


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("LOCK TABLE pursuit_documents IN ACCESS EXCLUSIVE MODE"))
    op.create_table(
        "pursuit_submissions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("pursuit_id", sa.Integer(), sa.ForeignKey("pursuits.id", ondelete="CASCADE"), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("id", "pursuit_id", name="uq_pursuit_submission_pursuit"),
    )
    op.create_index("ix_pursuit_submissions_pursuit", "pursuit_submissions", ["pursuit_id", "sent_at"])
    op.add_column("pursuit_documents", sa.Column("submission_id", sa.Integer(), nullable=True))
    bind.execute(SUBMIT_SENT_CVS)
    bind.execute(LINK_SENT_CVS)
    op.create_foreign_key(
        "fk_pursuit_document_submission", "pursuit_documents", "pursuit_submissions",
        ["submission_id", "pursuit_id"], ["id", "pursuit_id"],
    )
    op.drop_constraint("uq_pursuit_document_kind", "pursuit_documents", type_="unique")
    op.create_index(
        "uq_pursuit_document_draft", "pursuit_documents", ["pursuit_id", "kind"],
        unique=True, postgresql_where=sa.text("submission_id IS NULL"),
    )
    op.create_unique_constraint("uq_pursuit_document_submission_kind", "pursuit_documents", ["submission_id", "kind"])
    op.drop_constraint("ck_pursuit_document_kind", "pursuit_documents", type_="check")
    op.create_check_constraint("ck_pursuit_document_kind", "pursuit_documents", "kind IN ('cv', 'letter')")
    op.drop_column("pursuit_documents", "sent_at")


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("LOCK TABLE pursuit_documents, pursuit_submissions IN ACCESS EXCLUSIVE MODE"))
    if bind.scalar(sa.text("SELECT EXISTS (SELECT 1 FROM pursuit_documents WHERE kind <> 'cv')")):
        raise RuntimeError("The cover letters kept with roles would be lost.")
    if bind.scalar(sa.text(
        "SELECT EXISTS (SELECT 1 FROM pursuit_documents GROUP BY pursuit_id HAVING count(*) > 1)"
    )):
        raise RuntimeError("A role keeps more than one CV: every one but one would be lost.")
    if bind.scalar(sa.text("""
        SELECT EXISTS (SELECT 1 FROM pursuit_submissions s
                       WHERE NOT EXISTS (SELECT 1 FROM pursuit_documents d WHERE d.submission_id = s.id))
    """)):
        raise RuntimeError("An application sent without a CV would be lost.")
    op.add_column("pursuit_documents", sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True))
    bind.execute(sa.text("""
        UPDATE pursuit_documents d SET sent_at = s.sent_at
        FROM pursuit_submissions s WHERE s.id = d.submission_id
    """))
    op.drop_constraint("ck_pursuit_document_kind", "pursuit_documents", type_="check")
    op.create_check_constraint("ck_pursuit_document_kind", "pursuit_documents", "kind IN ('cv')")
    op.drop_constraint("uq_pursuit_document_submission_kind", "pursuit_documents", type_="unique")
    op.drop_index("uq_pursuit_document_draft", table_name="pursuit_documents")
    op.create_unique_constraint("uq_pursuit_document_kind", "pursuit_documents", ["pursuit_id", "kind"])
    op.drop_constraint("fk_pursuit_document_submission", "pursuit_documents", type_="foreignkey")
    op.drop_column("pursuit_documents", "submission_id")
    op.drop_index("ix_pursuit_submissions_pursuit", table_name="pursuit_submissions")
    op.drop_table("pursuit_submissions")
