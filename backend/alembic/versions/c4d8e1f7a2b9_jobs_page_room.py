"""`jobs` keeps free space on each page for updates, and loses an index no query reads.

Most updates to a stored role change no indexed column. With room on the row's page
Postgres updates it in place (a HOT update) and leaves the table's indexes alone; on a
full page it writes a new row version elsewhere and an entry in every index. A row takes
about a quarter of a page, so the room is larger than `posting_inventory`'s. Existing
pages gain it as they are rewritten: nothing is rewritten or locked for long here.

`ix_jobs_embedding_hnsw` serves only a query that orders every role by distance. The
ranked list orders by the placed level first, search ranks only the rows its words
admitted, repost and twin detection compare within one company, and similar roles
compare with a joined row's vector, which Postgres never matches to an index order. So
none can use it, while every update outside its page adds to it.
"""

from alembic import op

revision = "c4d8e1f7a2b9"
down_revision = "e7a3c9d1f582"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE jobs SET (fillfactor = 70)")
    op.drop_index("ix_jobs_embedding_hnsw", table_name="jobs")


def downgrade() -> None:
    op.create_index(
        "ix_jobs_embedding_hnsw", "jobs", ["embedding"],
        postgresql_using="hnsw", postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.execute("ALTER TABLE jobs RESET (fillfactor)")
