"""What the person told their assistants about themselves, for every role.

`told_entries` holds one row per thing told, in the person's words, with its
day and the role it came up on. The lines the notes on a CV already hold are
carried over once each, under the day of the newest notes that hold them, and
marked as not exact: the notes never kept a day per line. The notes keep theirs.

Going back drops the entries, so it is refused while any are kept.
"""

import unicodedata

import sqlalchemy as sa

from alembic import op

revision = "e7a3c9d1f582"
down_revision = "c5b2e8d4f613"
branch_labels = None
depends_on = None


def _same(words: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", words).casefold().split()).rstrip(".!。 ")


def upgrade() -> None:
    table = op.create_table(
        "told_entries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("words", sa.Text(), nullable=False),
        sa.Column("topic", sa.Text(), nullable=False),
        sa.Column("asked", sa.Text(), nullable=True),
        sa.Column("job_id", sa.Integer(), sa.ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("role_title", sa.Text(), nullable=True),
        sa.Column("role_company", sa.Text(), nullable=True),
        sa.Column("pinned", sa.Boolean(), nullable=False),
        sa.Column("told_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("told_at_exact", sa.Boolean(), nullable=False),
        sa.Column("made_by", sa.String(16), nullable=False),
        sa.Column("host", sa.String(32), nullable=True),
        sa.Column("superseded_by", sa.Integer(), sa.ForeignKey("told_entries.id", ondelete="CASCADE"), nullable=True),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("hidden_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("made_by IN ('person', 'assistant')", name="ck_told_entry_made_by"),
        sa.CheckConstraint("(superseded_by IS NULL) = (superseded_at IS NULL)", name="ck_told_entry_superseded"),
        sa.CheckConstraint("superseded_by <> id", name="ck_told_entry_not_itself"),
    )
    op.create_index("ix_told_entries_job_id", "told_entries", ["job_id"])
    op.create_index("ix_told_entries_superseded_by", "told_entries", ["superseded_by"])

    kept, seen = [], set()
    notes = op.get_bind().execute(sa.text(
        "SELECT notes.told, notes.saved_at, jobs.id AS job_id, jobs.title, jobs.company FROM pursuit_cv_notes AS notes "
        "JOIN pursuits ON pursuits.id = notes.pursuit_id JOIN jobs ON jobs.id = pursuits.job_id "
        "ORDER BY notes.saved_at DESC, notes.pursuit_id"
    ))
    for row in notes:
        for line in row.told:
            if _same(line) in seen:
                continue
            seen.add(_same(line))
            kept.append({
                "words": line, "topic": "", "job_id": row.job_id, "role_title": row.title, "role_company": row.company,
                "pinned": False, "told_at": row.saved_at, "told_at_exact": False, "made_by": "assistant",
            })
    if kept:
        op.bulk_insert(table, kept)


def downgrade() -> None:
    op.execute("LOCK TABLE told_entries IN ACCESS EXCLUSIVE MODE")
    kept = op.get_bind().scalar(sa.text("SELECT count(*) FROM told_entries"))
    if kept:
        raise RuntimeError(f"{kept} things the person told their assistants are kept, which going back would delete")
    op.drop_index("ix_told_entries_superseded_by", table_name="told_entries")
    op.drop_index("ix_told_entries_job_id", table_name="told_entries")
    op.drop_table("told_entries")
