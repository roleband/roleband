"""A re-estimate stages its rows: `job_comp_estimate_staged`.

One new table; no existing row is rewritten. A switch under way resumes from its
cursor: the rows its batches wrote before this revision are already in
`job_comp_estimate`, and the rest are staged and moved in when it applies.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "333df79e2d8b"
down_revision = "5c2e8a17d4f3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "job_comp_estimate_staged",
        sa.Column("job_id", sa.Integer(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("source", sa.String(64), primary_key=True),
        sa.Column("target_fp", sa.String(64), nullable=False),
        sa.Column("comp_low", sa.BigInteger(), nullable=True),
        sa.Column("comp_high", sa.BigInteger(), nullable=True),
        sa.Column("comp_median", sa.BigInteger(), nullable=True),
        sa.Column("comp_currency", sa.String(8), nullable=False),
        sa.Column("comp_provenance", sa.Text(), nullable=True),
        sa.Column("comp_base_low", sa.BigInteger(), nullable=True),
        sa.Column("comp_base_median", sa.BigInteger(), nullable=True),
        sa.Column("comp_base_high", sa.BigInteger(), nullable=True),
        sa.Column("comp_component", sa.String(8), nullable=True),
        sa.Column("comp_provider", sa.String(32), nullable=True),
        sa.Column("comp_as_of", sa.Date(), nullable=True),
        sa.Column("sources", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("ref_fp", sa.String(64), nullable=True),
        sa.Column("estimated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    # The earlier code resumes a switch from its cursor and would find no rows
    # for the jobs before it: the switch starts again from the first job, its
    # moved report with it, so every job is estimated under its target. The
    # staged rows are rebuilt from jobs and the reference rows.
    bind = op.get_bind()
    bind.execute(sa.text("LOCK TABLE reference_state, job_comp_estimate_staged IN ACCESS EXCLUSIVE MODE"))
    bind.execute(sa.text(
        "UPDATE reference_state SET cursor_job_id = 0, target_report = "
        "'{\"jobs\": 0, \"moved\": 0, \"same\": 0, \"gained\": 0, \"lost\": 0, \"companies\": {}}'::jsonb "
        "WHERE target_fp IS NOT NULL"
    ))
    op.drop_table("job_comp_estimate_staged")
