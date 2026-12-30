"""An assistant's CV waits for the person beside the one they chose.

`pursuit_documents.awaiting_review` marks a draft the person's assistant put on
a role and the person has not chosen yet. Every file already kept was the
person's own act, so none waits. A role may hold one draft to send and one that
waits, of each kind, so the one unique index becomes two. `chosen_at` is when
the person chose such a draft.

A next step may carry the kind `review_cv`: the CV step while a draft waits.

Going back is refused while a draft waits or an open step asks for its review:
the older code would send a file the person never chose. A finished review step
goes back to the one kind the older code knows.
The history of what was done stays as it was written, in words the older code
does not know: it cannot show the History of a role with an assistant's CV.
"""

import sqlalchemy as sa

from alembic import op

revision = "d18c4f70a6be"
down_revision = "b3e7d5a9c1f4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "pursuit_documents",
        sa.Column("awaiting_review", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("pursuit_documents", sa.Column("chosen_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        "ck_pursuit_document_review", "pursuit_documents",
        "NOT (awaiting_review AND (submission_id IS NOT NULL OR chosen_at IS NOT NULL))",
    )
    op.drop_index("uq_pursuit_document_draft", table_name="pursuit_documents")
    op.create_index(
        "uq_pursuit_document_draft", "pursuit_documents", ["pursuit_id", "kind"], unique=True,
        postgresql_where=sa.text("submission_id IS NULL AND NOT awaiting_review"),
    )
    op.create_index(
        "uq_pursuit_document_review", "pursuit_documents", ["pursuit_id", "kind"], unique=True,
        postgresql_where=sa.text("awaiting_review"),
    )
    op.drop_constraint("ck_pursuit_step_kind", "pursuit_steps", type_="check")
    op.create_check_constraint("ck_pursuit_step_kind", "pursuit_steps", "kind IN ('tailor_cv', 'review_cv')")


def downgrade() -> None:
    bind = op.get_bind()
    waiting = bind.scalar(sa.text("SELECT count(*) FROM pursuit_documents WHERE awaiting_review"))
    steps = bind.scalar(sa.text("SELECT count(*) FROM pursuit_steps WHERE kind = 'review_cv' AND done_at IS NULL"))
    if waiting or steps:
        raise RuntimeError(
            f"{waiting} drafts wait for the person and {steps} open steps say so; choose or discard the drafts, "
            "and finish the steps, before going back"
        )
    op.execute("UPDATE pursuit_steps SET kind = 'tailor_cv', text = 'Tailor your CV' WHERE kind = 'review_cv'")
    op.drop_constraint("ck_pursuit_step_kind", "pursuit_steps", type_="check")
    op.create_check_constraint("ck_pursuit_step_kind", "pursuit_steps", "kind IN ('tailor_cv')")
    op.drop_index("uq_pursuit_document_review", table_name="pursuit_documents")
    op.drop_index("uq_pursuit_document_draft", table_name="pursuit_documents")
    op.create_index(
        "uq_pursuit_document_draft", "pursuit_documents", ["pursuit_id", "kind"], unique=True,
        postgresql_where=sa.text("submission_id IS NULL"),
    )
    op.drop_constraint("ck_pursuit_document_review", "pursuit_documents", type_="check")
    op.drop_column("pursuit_documents", "chosen_at")
    op.drop_column("pursuit_documents", "awaiting_review")
