"""An application's interview rounds are a sequence, and a round's date is optional.

Each round gets its place among its pursuit's rounds (`position`, 1 for the
first), numbered in the order the rounds were scheduled, ties broken by the
order they were added. `scheduled_at` may be NULL for a round whose date is
not known yet; such a round is never all-day. A round keeps the keys of the
preparation it ticked (`prepared`), and a name a calendar knows it by
(`calendar_uid`): a round that already existed keeps the name its calendar
file was saved under, `interview-<id>@roleband`, so saving it again updates
that event rather than adding a second one.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "eba41c1e2124"
down_revision = "f64528a1b69f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pursuit_interviews", sa.Column("position", sa.Integer(), nullable=True))
    op.execute(
        """
        UPDATE pursuit_interviews AS round
        SET position = ordered.n
        FROM (
            SELECT id, row_number() OVER (PARTITION BY pursuit_id ORDER BY scheduled_at, id) AS n
            FROM pursuit_interviews
        ) AS ordered
        WHERE ordered.id = round.id
        """
    )
    op.alter_column("pursuit_interviews", "position", nullable=False)
    op.create_check_constraint("ck_pursuit_interview_position", "pursuit_interviews", "position >= 1")
    op.create_unique_constraint(
        "uq_pursuit_interview_position",
        "pursuit_interviews",
        ["pursuit_id", "position"],
        deferrable=True,
    )

    op.alter_column("pursuit_interviews", "scheduled_at", existing_type=sa.DateTime(timezone=True), nullable=True)
    op.create_check_constraint(
        "ck_pursuit_interview_all_day_dated", "pursuit_interviews", "scheduled_at IS NOT NULL OR NOT all_day"
    )

    op.add_column(
        "pursuit_interviews",
        sa.Column(
            "prepared",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.create_check_constraint(
        "ck_pursuit_interview_prepared", "pursuit_interviews", "jsonb_typeof(prepared) = 'array'"
    )

    op.add_column("pursuit_interviews", sa.Column("calendar_uid", sa.String(length=255), nullable=True))
    op.execute("UPDATE pursuit_interviews SET calendar_uid = 'interview-' || id || '@roleband'")
    op.alter_column(
        "pursuit_interviews",
        "calendar_uid",
        nullable=False,
        server_default=sa.text("(gen_random_uuid()::text || '@roleband')"),
    )
    op.create_unique_constraint("uq_pursuit_interview_calendar_uid", "pursuit_interviews", ["calendar_uid"])


def downgrade() -> None:
    # A round with no date has no place in the older table, which requires
    # one; it is never dropped to make room, so the downgrade stops instead.
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pursuit_interviews WHERE scheduled_at IS NULL) THEN
                RAISE EXCEPTION 'pursuit_interviews holds rounds with no date; give each a date before downgrading';
            END IF;
        END
        $$
        """
    )
    op.drop_constraint("uq_pursuit_interview_calendar_uid", "pursuit_interviews", type_="unique")
    op.drop_column("pursuit_interviews", "calendar_uid")
    op.drop_constraint("ck_pursuit_interview_prepared", "pursuit_interviews", type_="check")
    op.drop_column("pursuit_interviews", "prepared")
    op.drop_constraint("ck_pursuit_interview_all_day_dated", "pursuit_interviews", type_="check")
    op.alter_column("pursuit_interviews", "scheduled_at", existing_type=sa.DateTime(timezone=True), nullable=False)
    op.drop_constraint("uq_pursuit_interview_position", "pursuit_interviews", type_="unique")
    op.drop_constraint("ck_pursuit_interview_position", "pursuit_interviews", type_="check")
    op.drop_column("pursuit_interviews", "position")
