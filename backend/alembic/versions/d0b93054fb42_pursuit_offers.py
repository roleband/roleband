"""An offer belongs to its application: `pursuit_offers`.

The one offer kept in `app_settings` (`stock_offer`) moves into the table. It
is attached to the application its `started_from` names when exactly one
matches (the same company and title, or the one at Offer or Accepted among
several), and otherwise stays unattached, where the Stock tab reads it. A
stored offer this shape cannot read stays in `app_settings` untouched.
Private-company valuations stay in `app_settings`: they are per company.
"""

import json
import math
import re
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "d0b93054fb42"
down_revision = "c71d0e5a9f38"
branch_labels = None
depends_on = None

OFFER_KEY = "stock_offer"
_TERMS = {"company", "listed", "base", "bonus_pct", "vehicle", "grant_unit", "grant", "strike", "price", "vesting", "sign_on"}


def upgrade() -> None:
    # Every revision comes from one sequence, so a removed offer's revision is
    # never its replacement's. Owned by the column, it goes with the table.
    op.execute("CREATE SEQUENCE pursuit_offer_revisions")
    op.create_table(
        "pursuit_offers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("revision", sa.Integer(), nullable=False, server_default=sa.text("nextval('pursuit_offer_revisions')")),
        sa.Column("pursuit_id", sa.Integer(), sa.ForeignKey("pursuits.id", ondelete="CASCADE"), nullable=True),
        sa.Column("terms", postgresql.JSONB(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default=sa.text("'USD'")),
        sa.Column("answered", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("started_from", postgresql.JSONB(), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("revision >= 1", name="ck_pursuit_offer_revision"),
        sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name="ck_pursuit_offer_currency"),
        sa.CheckConstraint("jsonb_typeof(terms) = 'object'", name="ck_pursuit_offer_terms"),
        sa.UniqueConstraint("pursuit_id", name="pursuit_offers_pursuit_id_key"),
    )
    op.execute("ALTER SEQUENCE pursuit_offer_revisions OWNED BY pursuit_offers.revision")
    op.create_index("ix_pursuit_offers_expires_at", "pursuit_offers", ["expires_at"])
    op.create_index(
        "uq_pursuit_offers_unattached",
        "pursuit_offers",
        [sa.text("(pursuit_id IS NULL)")],
        unique=True,
        postgresql_where=sa.text("pursuit_id IS NULL"),
    )
    _move_kept_offer(op.get_bind())


def _move_kept_offer(bind) -> None:
    stored = bind.execute(sa.text("SELECT value FROM app_settings WHERE key = :key"), {"key": OFFER_KEY}).scalar()
    offer = _readable(stored)
    if offer is None:
        return
    origin = offer["started_from"]
    # An offer whose company changed after it was started from a role is no
    # longer that role's: it stays unattached.
    same = origin is not None and origin["company"] == offer["inputs"]["company"]
    pursuit_id = _matching_pursuit(bind, origin) if same else None
    saved = _saved_at(offer.get("saved_at"))
    bind.execute(
        sa.text(
            "INSERT INTO pursuit_offers (pursuit_id, terms, answered, started_from, created_at, updated_at)"
            " VALUES (:pursuit_id, CAST(:terms AS jsonb), CAST(:answered AS jsonb), CAST(:origin AS jsonb), :saved, :saved)"
        ),
        {
            "pursuit_id": pursuit_id,
            "terms": json.dumps(offer["inputs"]),
            "answered": json.dumps(offer["answered"]),
            "origin": None if origin is None else json.dumps(origin),
            "saved": saved,
        },
    )
    bind.execute(sa.text("DELETE FROM app_settings WHERE key = :key"), {"key": OFFER_KEY})


def _readable(stored: object) -> dict | None:
    """The kept offer when the table's reader (`user_profile.offer.OfferTerms`)
    can read every term of it. A migration keeps its own copy of those rules:
    the app's shape may change after this revision, the moved row may not."""
    if not isinstance(stored, dict):
        return None
    inputs, answered, origin = stored.get("inputs"), stored.get("answered", []), stored.get("started_from")
    if not _terms_readable(inputs) or not isinstance(answered, list):
        return None
    if origin is not None and not (isinstance(origin, dict) and isinstance(origin.get("company"), str)):
        return None
    return {**stored, "answered": answered, "started_from": origin}


def _number(value: object, top: float, *, below: bool = False) -> bool:
    # An int is compared as it is: one too large for a float is out of bounds,
    # never an error that stops the upgrade.
    if isinstance(value, bool) or not isinstance(value, int | float):
        return False
    if isinstance(value, float) and not math.isfinite(value):
        return False
    return 0 <= value and (value < top if below else value <= top)


def _figure(value: object) -> bool:
    return value is None or _number(value, 1e13, below=True)


def _terms_readable(inputs: object) -> bool:
    if not isinstance(inputs, dict) or set(inputs) != _TERMS:
        return False
    company, vesting, sign_on, bonus = inputs["company"], inputs["vesting"], inputs["sign_on"], inputs["bonus_pct"]
    return (
        isinstance(company, str) and len(company) <= 120 and re.fullmatch(r"(|[a-z0-9][a-z0-9-]*)", company) is not None
        and isinstance(inputs["listed"], bool)
        and all(_figure(inputs[key]) for key in ("base", "grant", "strike", "price"))
        and (bonus is None or _number(bonus, 1000))
        and inputs["vehicle"] in ("rsu", "options")
        and inputs["grant_unit"] in ("dollars", "shares")
        and (vesting is None or (
            isinstance(vesting, list) and 1 <= len(vesting) <= 4
            and all(year is None or _number(year, 100) for year in vesting)
        ))
        and isinstance(sign_on, list) and len(sign_on) == 2 and all(_figure(year) for year in sign_on)
    )


def _matching_pursuit(bind, origin: dict) -> int | None:
    """The one application the offer was started from: its company, and its
    title when the origin names one. Among several, the one at Offer or
    Accepted, when exactly one is."""
    rows = bind.execute(
        sa.text(
            "SELECT p.id, p.stage FROM pursuits p JOIN jobs j ON j.id = p.job_id"
            " WHERE j.company = :company AND (CAST(:title AS text) IS NULL OR lower(j.title) = lower(:title))"
        ),
        {"company": origin["company"], "title": origin.get("title")},
    ).all()
    if len(rows) == 1:
        return rows[0].id
    at_offer = [row.id for row in rows if row.stage in ("offer", "accepted")]
    return at_offer[0] if len(at_offer) == 1 else None


def _saved_at(value: object) -> datetime:
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            parsed = None
        if parsed is not None:
            return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
    return datetime.now(UTC)


def downgrade() -> None:
    # Refuses while an offer would be lost: the earlier schema keeps one offer
    # and attaches it to nothing. The calculator's own offer goes back to
    # `app_settings`.
    bind = op.get_bind()
    attached = bind.execute(sa.text("SELECT count(*) FROM pursuit_offers WHERE pursuit_id IS NOT NULL")).scalar()
    if attached:
        raise RuntimeError(
            f"refusing to downgrade: {attached} offers are attached to applications and the earlier schema has nowhere to keep them"
        )
    row = bind.execute(
        sa.text("SELECT terms, answered, started_from, updated_at FROM pursuit_offers WHERE pursuit_id IS NULL")
    ).first()
    if row is not None:
        value = {
            "inputs": row.terms,
            "answered": row.answered,
            "started_from": row.started_from,
            "saved_at": row.updated_at.isoformat(),
        }
        bind.execute(
            sa.text(
                "INSERT INTO app_settings (key, value) VALUES (:key, CAST(:value AS jsonb))"
                " ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value"
            ),
            {"key": OFFER_KEY, "value": json.dumps(value)},
        )
    op.drop_index("uq_pursuit_offers_unattached", table_name="pursuit_offers")
    op.drop_index("ix_pursuit_offers_expires_at", table_name="pursuit_offers")
    op.drop_table("pursuit_offers")
