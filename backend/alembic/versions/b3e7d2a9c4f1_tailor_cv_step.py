"""A role's Tailor your CV step, and the CV the person keeps with a role."""

import sqlalchemy as sa

from alembic import op

revision = "b3e7d2a9c4f1"
down_revision = "f6d8a3c2b7e1"
branch_labels = None
depends_on = None

#: A role that has reached a stage after applying is past the Tailor your CV
#: step, wherever it stands now: a later move to Researching or Networking
#: gives it none, as for a role that reaches Applied first from here on.
MARK_ROLES_PAST_THE_STEP = sa.text("""
    UPDATE pursuits SET cv_step_added_at = now()
    WHERE cv_step_added_at IS NULL
      AND (stage IN ('applied', 'interviewing', 'offer', 'accepted')
           OR EXISTS (
               SELECT 1 FROM pursuit_events e
               WHERE e.pursuit_id = pursuits.id
                 AND e.to_stage IN ('applied', 'interviewing', 'offer', 'accepted')))
""")


def upgrade() -> None:
    op.add_column("pursuit_steps", sa.Column("kind", sa.String(16), nullable=True))
    op.create_check_constraint("ck_pursuit_step_kind", "pursuit_steps", "kind IN ('tailor_cv')")
    op.add_column("pursuits", sa.Column("cv_step_added_at", sa.DateTime(timezone=True), nullable=True))
    op.get_bind().execute(MARK_ROLES_PAST_THE_STEP)
    op.create_table(
        "pursuit_documents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("pursuit_id", sa.Integer(), sa.ForeignKey("pursuits.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("filename", sa.Text(), nullable=False),
        sa.Column("media_type", sa.String(128), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("stored_name", sa.String(96), nullable=False, unique=True),
        sa.Column("attached_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("pursuit_id", "kind", name="uq_pursuit_document_kind"),
        sa.CheckConstraint("kind IN ('cv')", name="ck_pursuit_document_kind"),
        sa.CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="ck_pursuit_document_sha256"),
        sa.CheckConstraint("size_bytes >= 0", name="ck_pursuit_document_size"),
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("LOCK TABLE pursuits, pursuit_steps, pursuit_documents IN ACCESS EXCLUSIVE MODE"))
    if bind.scalar(sa.text("SELECT EXISTS (SELECT 1 FROM pursuit_documents)")):
        raise RuntimeError("The CVs kept with roles would be lost.")
    if bind.scalar(sa.text("SELECT EXISTS (SELECT 1 FROM pursuit_steps WHERE kind IS NOT NULL)")):
        raise RuntimeError("Tailor your CV steps would lose their kind.")
    op.drop_table("pursuit_documents")
    op.drop_column("pursuits", "cv_step_added_at")
    op.drop_constraint("ck_pursuit_step_kind", "pursuit_steps", type_="check")
    op.drop_column("pursuit_steps", "kind")
