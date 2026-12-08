"""The Pipeline board shows its Considering column to everyone.

A person who changed any column has a saved list of hidden columns, and that
list holds Considering whenever they kept the board's default for it. The board
now shows Considering by default, so the column leaves every saved list once;
the other columns stay as the person left them.
"""

from alembic import op

revision = "a3f7c2e9b1d4"
down_revision = "d7a3e9b1c5f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE app_settings
        SET value = jsonb_set(
            value,
            '{value}',
            COALESCE(
                (SELECT jsonb_agg(name ORDER BY position)
                 FROM jsonb_array_elements(value -> 'value') WITH ORDINALITY AS listed(name, position)
                 WHERE name <> '"saved"'::jsonb),
                '[]'::jsonb
            )
        )
        WHERE key = 'view_choice.pipeline.board-hidden'
          AND jsonb_typeof(value -> 'value') = 'array'
          AND value -> 'value' @> '["saved"]'::jsonb
        """
    )


def downgrade() -> None:
    # Whether a person hid Considering themself or kept the old default is not
    # recorded, so the column is not hidden again: a shown column is one click
    # from hidden, where a wrongly hidden one could not be told apart.
    pass
