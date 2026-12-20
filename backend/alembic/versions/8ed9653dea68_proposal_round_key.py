"""A proposal's key names its round: `uq_pursuit_proposal_source` gains
`interview_id`, NULLS NOT DISTINCT.

One mail that moves two rounds is two proposals, one for each round, and a
new round (no `interview_id`) stays one proposal for each message as before.
Rows already stored are unique under the narrower key, so they are unique
under this one; no row is rewritten.
"""

from alembic import op

revision = "8ed9653dea68"
down_revision = "333df79e2d8b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("uq_pursuit_proposal_source", "pursuit_proposals", type_="unique")
    op.create_unique_constraint(
        "uq_pursuit_proposal_source",
        "pursuit_proposals",
        ["pursuit_id", "source", "source_ref", "kind", "interview_id"],
        postgresql_nulls_not_distinct=True,
    )


def downgrade() -> None:
    # Fails while one message holds proposals for two rounds of one role:
    # neither is deleted to make room for the narrower key.
    op.drop_constraint("uq_pursuit_proposal_source", "pursuit_proposals", type_="unique")
    op.create_unique_constraint(
        "uq_pursuit_proposal_source", "pursuit_proposals", ["pursuit_id", "source", "source_ref", "kind"]
    )
