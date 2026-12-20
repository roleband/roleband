"""Offers kept with applications, over HTTP and against real Postgres
(docs/decisions/0052-an-offer-belongs-to-its-application.md).

An application keeps one offer; the Stock tab's calculator keeps one of its
own. A write names the revision it read and is refused once the offer moved.
The deadline rings in the bell and follows a changed deadline. The upgrade
moves the one offer `app_settings` kept without losing it.
"""

from __future__ import annotations

import importlib.util
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType

import pytest
from sqlalchemy import select

from tests.api_errors import code_of
from tests.factories import add_pursuit, make_job
from tracker.api.usage_counter import ACTIONS, NOT_COUNTED
from tracker.db.models import AppSetting, Notification, Pursuit, PursuitOffer
from tracker.notifications.offer_expiry import reconcile_offer_expiry
from tracker.notifications.pursuit_due import generate_pursuit_due_notifications
from tracker.settings_store import set_enabled_locations, set_setting_dict

pytestmark = pytest.mark.asyncio

MIGRATION = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "d0b93054fb42_pursuit_offers.py"
READ = datetime(2026, 11, 2, tzinfo=UTC)

TERMS = {
    "company": "northwind", "listed": False, "base": 200_000, "bonus_pct": 10, "vehicle": "options",
    "grant_unit": "shares", "grant": 20_000, "strike": 15, "price": None, "vesting": [25, 25, 25, 25],
    "sign_on": [40_000, None],
}
CALCULATOR = {
    "inputs": {**TERMS, "company": "contoso", "listed": True, "vehicle": "rsu", "grant_unit": "dollars",
               "grant": 300_000, "strike": None},
    "answered": ["company", "base"],
    "started_from": {"company": "contoso", "title": "Staff Product Manager, c1"},
}


async def _roles(db_session) -> dict[str, int]:
    """Two roles at Offer: Northwind's states a yearly base band and has an
    estimate; Contoso's states nothing and has none."""
    northwind = make_job(
        "n1", company="northwind", disclosed_base_min=180_000, disclosed_base_max=220_000,
        disclosed_currency="USD", disclosed_pay_basis="base", disclosed_pay_period="year", structured_at=READ,
        level_basis="stated", comp_low=260_000, comp_median=300_000, comp_high=360_000,
        comp_base_low=190_000, comp_base_median=210_000, comp_base_high=230_000, comp_provenance="measured",
    )
    contoso = make_job("c1", company="contoso", structured_at=READ, level_basis="stated")
    db_session.add_all([northwind, contoso])
    await db_session.flush()
    for job in (northwind, contoso):
        await add_pursuit(db_session, job.id, stage="offer")
    await db_session.commit()
    return {"northwind": northwind.id, "contoso": contoso.id}


async def _put(api_client, job_id: int, *, revision: int = 0, status: int = 200, **over) -> dict:
    body = {"revision": revision, "terms": TERMS, "currency": "USD", **over}
    response = await api_client.put(f"/api/jobs/{job_id}/pursuit/offer", json=body)
    assert response.status_code == status, response.text
    return response.json()


async def _offers(api_client) -> list[dict]:
    response = await api_client.get("/api/offers")
    assert response.status_code == 200, response.text
    return response.json()["offers"]


async def test_an_offer_in_a_private_company_reads_against_the_roles_stated_and_estimated_pay(api_client, db_session):
    roles = await _roles(db_session)
    await api_client.put("/api/profile/offer/valuations/northwind",
                         json={"unit": "per_share", "grant_at": 25, "test_at": 35, "share_count": None})

    offer = (await _put(api_client, roles["northwind"]))["offer"]

    assert offer["role"]["job_id"] == roles["northwind"]
    assert offer["revision"] >= 1
    figures = offer["comparison"]["offer"]
    # 20,000 options at $35 tested over a $15 strike, over four even years.
    assert (figures["equity"], figures["valued"], figures["total"]) == (100_000, "entered", 320_000)
    stated, estimated = offer["comparison"]["stated"], offer["comparison"]["estimated"]
    assert (stated["status"], stated["measure"]["position"]) == ("compared", "within")
    assert (estimated["status"], estimated["total"]["position"]) == ("compared", "within")
    assert stated["ref"] != estimated["ref"]


async def test_two_offers_read_side_by_side_and_missing_evidence_is_said(api_client, db_session):
    roles = await _roles(db_session)
    await _put(api_client, roles["northwind"])
    await _put(api_client, roles["contoso"], terms={**TERMS, "company": "contoso", "listed": True,
                                                    "vehicle": "rsu", "grant_unit": "dollars", "strike": None})

    by_role = {o["role"]["job_id"]: o for o in await _offers(api_client)}

    contoso = by_role[roles["contoso"]]["comparison"]
    assert (contoso["stated"]["status"], contoso["estimated"]["status"]) == ("not_stated", "no_estimate")
    assert by_role[roles["northwind"]]["comparison"]["stated"]["status"] == "compared"


async def _seller(db_session, req: str, sentence: str) -> int:
    """A sales role at Offer whose posting states a $250-300K band of total pay."""
    text = f"Enterprise Account Executive\n\nYou will own a book of enterprise accounts.\n\n{sentence}\n"
    job = make_job(req, company="northwind", title="Enterprise Account Executive", family="sales_business_development",
                   description_text=text, disclosed_base_min=250_000, disclosed_base_max=300_000,
                   disclosed_currency="USD", disclosed_pay_basis="total", disclosed_pay_period="year",
                   disclosed_snippet="$250,000 - $300,000", structured_at=READ, level_basis="stated")
    db_session.add(job)
    await db_session.flush()
    await add_pursuit(db_session, job.id, stage="offer")
    await db_session.commit()
    return job.id


async def test_an_on_target_band_is_read_as_job_detail_names_it_against_base_and_bonus(api_client, db_session):
    on_target = await _seller(db_session, "ote1", "The On Target Earnings (OTE) range for this role is $250,000 - $300,000.")
    total = await _seller(db_session, "tc1", "The total compensation range for this role is $250,000 - $300,000.")
    # Base 160k, a 75% target and a 400k grant over four years: 280k at target, 380k in all.
    seller = {**TERMS, "listed": True, "vehicle": "rsu", "grant_unit": "dollars", "grant": 400_000, "strike": None,
              "base": 160_000, "bonus_pct": 75, "vesting": None}

    for job_id, named, figure, offer, position in (
        (on_target, True, "on_target", 280_000, "within"),
        (total, False, "total", 380_000, "above"),
    ):
        detail = (await api_client.get(f"/api/jobs/{job_id}")).json()
        assert detail["comp_package"]["on_target_earnings"] is named
        stated = (await _put(api_client, job_id, terms=seller))["offer"]["comparison"]["stated"]
        assert stated["status"] == "compared"
        assert (stated["measure"]["figure"], stated["measure"]["offer"], stated["measure"]["position"]) == (
            figure, offer, position,
        )


async def test_a_share_grant_in_pounds_asks_for_a_price_though_a_dollar_valuation_is_kept(api_client, db_session):
    roles = await _roles(db_session)
    kept = await api_client.put("/api/profile/offer/valuations/northwind",
                                json={"unit": "per_share", "grant_at": 40, "test_at": 40, "share_count": None})
    assert kept.status_code == 200, kept.text
    shares = {**TERMS, "vehicle": "rsu", "strike": None, "grant": 10_000}

    pounds = (await _put(api_client, roles["northwind"], terms=shares, currency="GBP"))["offer"]
    assert (pounds["comparison"]["offer"]["equity"], pounds["comparison"]["offer"]["equity_missing"]) == (None, "price")
    dollars = (await _put(api_client, roles["northwind"], terms=shares, currency="USD",
                          revision=pounds["revision"]))["offer"]["comparison"]["offer"]
    assert (dollars["equity"], dollars["valued"], dollars["equity_missing"]) == (100_000, "entered", None)


@pytest.mark.parametrize(
    ("places", "countries"),
    [
        (["london", "europe"], ["uk"]),
        (["sweden", "london"], ["uk", "sweden"]),
        (["silicon_valley", "united_states"], ["united_states"]),
        (["europe"], []),
    ],
    ids=["uk-city-and-region", "two-countries", "us-reader", "region-only"],
)
async def test_offers_name_the_countries_of_the_persons_places(api_client, db_session, places, countries):
    """A new offer's currency starts from these when its posting states none:
    each place's country once, a region that spans countries naming none."""
    await set_enabled_locations(db_session, places)
    await db_session.commit()
    response = await api_client.get("/api/offers")
    assert response.status_code == 200, response.text
    assert response.json()["place_countries"] == countries


async def test_the_roles_company_is_the_offers_whatever_the_form_sent(api_client, db_session):
    roles = await _roles(db_session)
    offer = (await _put(api_client, roles["northwind"], terms={**TERMS, "company": "contoso"}))["offer"]
    assert offer["terms"]["company"] == "northwind"


async def test_a_write_from_a_stale_read_is_refused_and_names_the_revision_it_is_at(api_client, db_session):
    roles = await _roles(db_session)
    read = (await _put(api_client, roles["northwind"]))["offer"]["revision"]
    # Another window changed the notes meanwhile.
    moved = await api_client.patch(f"/api/jobs/{roles['northwind']}/pursuit/offer",
                                   json={"revision": read, "notes": "Ask for 15% more base"})
    assert moved.status_code == 200, moved.text
    now_at = moved.json()["offer"]["revision"]
    assert now_at != read

    stale = await _put(api_client, roles["northwind"], revision=read, status=409, notes="Accept as is")
    assert code_of(stale) == "offer-moved"
    assert stale["detail"]["params"] == {"current": now_at, "expected": read}
    # A second "first" offer for the same role is a stale write too.
    assert code_of(await _put(api_client, roles["northwind"], revision=0, status=409)) == "offer-moved"
    gone = await api_client.delete(f"/api/jobs/{roles['northwind']}/pursuit/offer", params={"revision": read})
    assert gone.status_code == 409

    [kept] = await _offers(api_client)
    assert kept["notes"] == "Ask for 15% more base"


async def test_a_page_holding_a_removed_offer_cannot_write_over_the_one_recorded_after_it(api_client, db_session):
    roles = await _roles(db_session)
    url = f"/api/jobs/{roles['northwind']}/pursuit/offer"
    first = (await _put(api_client, roles["northwind"], notes="First offer"))["offer"]
    # Another window removes it and records the revised offer in its place.
    assert (await api_client.delete(url, params={"revision": first["revision"]})).status_code == 200
    second = (await _put(api_client, roles["northwind"], notes="Revised offer"))["offer"]
    assert second["revision"] != first["revision"]

    # The first window still holds the removed offer's revision.
    stale = await api_client.patch(url, json={"revision": first["revision"], "notes": "Accept the first"})
    assert stale.status_code == 409 and code_of(stale.json()) == "offer-moved"
    assert (await api_client.delete(url, params={"revision": first["revision"]})).status_code == 409
    [kept] = await _offers(api_client)
    assert (kept["id"], kept["notes"]) == (second["id"], "Revised offer")


async def test_a_stock_tab_offer_cleared_and_entered_again_is_not_the_one_a_page_read(api_client, db_session):
    roles = await _roles(db_session)
    assert (await api_client.put("/api/profile/offer", json=CALCULATOR)).status_code == 200
    [read] = await _offers(api_client)
    await api_client.delete("/api/profile/offer")
    assert (await api_client.put("/api/profile/offer", json=CALCULATOR)).status_code == 200
    [again] = await _offers(api_client)
    assert again["revision"] != read["revision"]

    attach = f"/api/jobs/{roles['contoso']}/pursuit/offer/attach"
    stale = await api_client.post(attach, json={"revision": read["revision"]})
    assert stale.status_code == 409 and code_of(stale.json()) == "offer-moved"
    taken = await api_client.post(attach, json={"revision": again["revision"]})
    assert taken.status_code == 200, taken.text


async def test_a_flush_that_changes_nothing_keeps_the_revision(db_session):
    roles = await _roles(db_session)
    pursuit = await db_session.scalar(select(Pursuit).where(Pursuit.job_id == roles["contoso"]))
    offer = PursuitOffer(pursuit_id=pursuit.id, terms=TERMS, answered=[], notes="Same")
    db_session.add(offer)
    await db_session.commit()
    await db_session.refresh(offer)
    read = offer.revision

    offer.notes = "Same"
    await db_session.commit()
    await db_session.refresh(offer)
    assert offer.revision == read
    offer.notes = "Changed"
    await db_session.commit()
    await db_session.refresh(offer)
    assert offer.revision != read


async def test_a_patch_keeps_what_it_leaves_out_and_cannot_clear_the_terms(api_client, db_session):
    roles = await _roles(db_session)
    await _put(api_client, roles["northwind"], start_date="2027-01-04")
    url = f"/api/jobs/{roles['northwind']}/pursuit/offer"

    read = (await _offers(api_client))[0]["revision"]
    refused = await api_client.patch(url, json={"revision": read, "terms": None})
    assert refused.status_code == 422
    changed = (await api_client.patch(url, json={"revision": read, "notes": "Cite the posted band"})).json()["offer"]
    assert (changed["start_date"], changed["terms"]["base"]) == ("2027-01-04", 200_000)


async def test_an_offer_cannot_be_kept_for_a_role_not_on_the_board_nor_from_figures_it_cannot_hold(api_client, db_session):
    roles = await _roles(db_session)
    stray = make_job("x1", company="northwind")
    db_session.add(stray)
    await db_session.commit()
    assert code_of(await _put(api_client, stray.id, status=404)) == "application-not-found"
    for bad in ({**TERMS, "base": -1}, {**TERMS, "vesting": [50, 50, 50, 50, 50]}, {**TERMS, "invented": 1}):
        await _put(api_client, roles["northwind"], terms=bad, status=422)
    await _put(api_client, roles["northwind"], currency="usd", status=422)
    assert await _offers(api_client) == []


async def test_the_stock_tabs_offer_stays_its_own_until_a_role_takes_it(api_client, db_session):
    roles = await _roles(db_session)
    assert (await api_client.put("/api/profile/offer", json=CALCULATOR)).status_code == 200
    await _put(api_client, roles["northwind"])
    [_, calculator] = await _offers(api_client)
    assert calculator["role"] is None
    assert calculator["comparison"]["stated"]["status"] == "no_role"

    held = await api_client.post(f"/api/jobs/{roles['northwind']}/pursuit/offer/attach", json={"revision": calculator["revision"]})
    assert code_of(held.json()) == "offer-held"
    taken = await api_client.post(f"/api/jobs/{roles['contoso']}/pursuit/offer/attach", json={"revision": calculator["revision"]})
    assert taken.status_code == 200, taken.text
    assert taken.json()["offer"]["role"]["job_id"] == roles["contoso"]
    assert taken.json()["offer"]["terms"]["base"] == 200_000

    # The calculator starts again empty, and keeps working.
    assert (await api_client.get("/api/profile/offer")).json()["offer"] is None
    assert (await api_client.put("/api/profile/offer", json=CALCULATOR)).status_code == 200
    by_role = {o["role"]["job_id"] if o["role"] else None: o for o in await _offers(api_client)}
    stale = await api_client.post(f"/api/jobs/{roles['northwind']}/pursuit/offer/attach",
                                  json={"revision": by_role[None]["revision"]})
    assert code_of(stale.json()) == "offer-held"
    removed = await api_client.delete(f"/api/jobs/{roles['northwind']}/pursuit/offer",
                                      params={"revision": by_role[roles["northwind"]]["revision"]})
    assert removed.status_code == 200, removed.text
    await api_client.delete("/api/profile/offer")
    nothing = await api_client.post(f"/api/jobs/{roles['northwind']}/pursuit/offer/attach",
                                    json={"revision": by_role[None]["revision"]})
    assert nothing.status_code == 404
    assert code_of(nothing.json()) == "offer-not-found"


# --- the deadline in the bell -----------------------------------------------------


async def _reminders(db_session) -> list[Notification]:
    db_session.expire_all()
    return list((await db_session.scalars(select(Notification).where(Notification.source_type == "offer"))).all())


async def test_an_expiring_offer_rings_and_its_reminder_follows_a_changed_deadline(api_client, db_session):
    roles = await _roles(db_session)
    url = f"/api/jobs/{roles['northwind']}/pursuit/offer"
    soon = datetime.now(UTC) + timedelta(days=1, hours=1)
    revision = (await _put(api_client, roles["northwind"], expires_at=soon.isoformat()))["offer"]["revision"]

    async def deadline(at: datetime) -> None:
        nonlocal revision
        response = await api_client.patch(url, json={"revision": revision, "expires_at": at.isoformat()})
        assert response.status_code == 200, response.text
        revision = response.json()["offer"]["revision"]

    [rung] = await _reminders(db_session)
    assert (rung.category, rung.priority, rung.job_id) == ("pursuit_due", "high", roles["northwind"])
    assert rung.meta["say"]["title"]["p"]["when"] == {"k": "notif-offer-expires-in", "p": {"days": 1}}
    assert rung.meta["say"]["body"][0]["k"] == "notif-offer-expires-body"
    rung.read_at = datetime.now(UTC)
    await db_session.commit()

    # The company gave another day: a new reminder, unread.
    later = soon + timedelta(days=1)
    await deadline(later)
    [moved] = await _reminders(db_session)
    assert moved.read_at is None
    assert moved.meta["say"]["title"]["p"]["when"] == {"k": "notif-offer-expires-in", "p": {"days": 2}}
    assert datetime.fromisoformat(moved.meta["expires_at"]) == later

    # A deadline past the notice retracts it; one passed says it expired.
    await deadline(soon + timedelta(days=10))
    assert await _reminders(db_session) == []
    await deadline(datetime.now(UTC) - timedelta(hours=3))
    [lapsed] = await _reminders(db_session)
    assert lapsed.meta["say"]["title"]["p"]["when"] == {"k": "notif-offer-expired", "p": {}}
    # A lapsed offer cannot be accepted as it stands: its body asks, never offers to accept.
    assert lapsed.meta["say"]["body"][0]["k"] == "notif-offer-expired-body"
    assert "accept" not in lapsed.body.lower()


async def test_an_offer_on_a_role_out_of_the_pipeline_is_kept_and_rings_again_once_it_returns(api_client, db_session):
    roles = await _roles(db_session)
    soon = datetime.now(UTC) + timedelta(days=1, hours=1)
    await _put(api_client, roles["northwind"], expires_at=soon.isoformat())
    assert len(await _reminders(db_session)) == 1

    assert (await api_client.delete(f"/api/jobs/{roles['northwind']}/favorite")).status_code == 200

    assert await _reminders(db_session) == []
    assert roles["northwind"] in [o["role"]["job_id"] for o in await _offers(api_client) if o.get("role")]

    await api_client.put(f"/api/jobs/{roles['northwind']}/favorite", params={"restore": "true"})
    [rung] = await _reminders(db_session)
    assert rung.job_id == roles["northwind"]


async def test_a_deadline_that_passes_rings_again_though_its_reminder_was_read(api_client, db_session):
    roles = await _roles(db_session)
    deadline = datetime.now(UTC) + timedelta(hours=5)
    await _put(api_client, roles["northwind"], expires_at=deadline.isoformat())
    [soon] = await _reminders(db_session)
    assert soon.meta["say"]["title"]["p"]["when"] == {"k": "notif-offer-expires-soon", "p": {}}
    soon.read_at = datetime.now(UTC)
    await db_session.commit()

    # A pass before the deadline keeps the read reminder as it is.
    await reconcile_offer_expiry(db_session, deadline - timedelta(hours=1))
    await db_session.commit()
    [still] = await _reminders(db_session)
    assert (still.id, still.read_at is not None) == (soon.id, True)

    # The deadline passes: a new reminder, unread, that says it expired.
    await reconcile_offer_expiry(db_session, deadline + timedelta(hours=1))
    await db_session.commit()
    [lapsed] = await _reminders(db_session)
    assert lapsed.id != soon.id and lapsed.read_at is None
    assert lapsed.meta["say"]["title"]["p"]["when"] == {"k": "notif-offer-expired", "p": {}}

    # Later passes leave it as the person left it.
    lapsed.read_at = datetime.now(UTC)
    await db_session.commit()
    await reconcile_offer_expiry(db_session, deadline + timedelta(days=1))
    await db_session.commit()
    [kept] = await _reminders(db_session)
    assert (kept.id, kept.read_at is not None) == (lapsed.id, True)


async def test_an_offer_that_ends_its_application_or_is_removed_rings_no_more(api_client, db_session):
    roles = await _roles(db_session)
    soon = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    await _put(api_client, roles["northwind"], expires_at=soon)
    contoso = (await _put(api_client, roles["contoso"], expires_at=soon,
                          terms={**TERMS, "company": "contoso", "vehicle": "rsu", "grant_unit": "dollars",
                                 "strike": None}))["offer"]
    assert len(await _reminders(db_session)) == 2

    declined = await api_client.put(f"/api/jobs/{roles['northwind']}/pursuit", json={"stage": "declined"})
    assert declined.status_code == 200, declined.text
    removed = await api_client.delete(f"/api/jobs/{roles['contoso']}/pursuit/offer",
                                      params={"revision": contoso["revision"]})
    assert removed.status_code == 200, removed.text

    assert await _reminders(db_session) == []


async def test_the_reminder_pass_on_its_own_finds_an_offer_whose_notice_began(db_session):
    roles = await _roles(db_session)
    pursuit = await db_session.scalar(select(Pursuit).where(Pursuit.job_id == roles["contoso"]))
    db_session.add(PursuitOffer(pursuit_id=pursuit.id, terms=TERMS, answered=[],
                                expires_at=datetime.now(UTC) + timedelta(hours=5)))
    await db_session.commit()

    await generate_pursuit_due_notifications(db_session)
    await db_session.commit()

    [rung] = await _reminders(db_session)
    assert rung.meta["say"]["title"]["p"]["when"] == {"k": "notif-offer-expires-soon", "p": {}}


async def test_no_offer_route_is_a_usage_action():
    routes = [
        ("PUT", "/api/jobs/{job_id}/pursuit/offer"),
        ("PATCH", "/api/jobs/{job_id}/pursuit/offer"),
        ("DELETE", "/api/jobs/{job_id}/pursuit/offer"),
        ("POST", "/api/jobs/{job_id}/pursuit/offer/attach"),
    ]
    assert [r for r in routes if r in ACTIONS] == []
    assert all(r in NOT_COUNTED for r in routes)


# --- the upgrade ---------------------------------------------------------------------


def _migration() -> ModuleType:
    spec = importlib.util.spec_from_file_location("pursuit_offers", MIGRATION)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def _move(db_session, stored: dict) -> None:
    await set_setting_dict(db_session, "stock_offer", stored)
    await db_session.commit()
    module = _migration()
    await (await db_session.connection()).run_sync(module._move_kept_offer)
    await db_session.commit()
    db_session.expire_all()


async def _kept(db_session) -> list[PursuitOffer]:
    return list((await db_session.scalars(select(PursuitOffer))).all())


async def test_the_upgrade_attaches_the_kept_offer_to_the_application_it_was_started_from(api_client, db_session):
    roles = await _roles(db_session)
    await _move(db_session, {**CALCULATOR, "saved_at": "2026-11-10T09:30:00+00:00"})

    [offer] = await _kept(db_session)
    assert offer.terms == CALCULATOR["inputs"]
    assert offer.updated_at == datetime(2026, 11, 10, 9, 30, tzinfo=UTC)
    assert await db_session.get(AppSetting, "stock_offer") is None
    # Read and written through the routes like any offer recorded since.
    [read] = await _offers(api_client)
    assert read["role"]["job_id"] == roles["contoso"]
    changed = await api_client.patch(f"/api/jobs/{roles['contoso']}/pursuit/offer",
                                     json={"revision": read["revision"], "notes": "Moved from the Stock tab"})
    assert changed.status_code == 200, changed.text
    assert (await api_client.get("/api/profile/offer")).json()["offer"] is None


async def test_the_upgrade_keeps_an_offer_no_one_application_matches_in_the_stock_tab(api_client, db_session):
    await _roles(db_session)
    origin = {"company": "northwind", "title": None}
    # Two roles at Northwind, both at Offer: no one of them is the origin.
    second = make_job("n2", company="northwind")
    db_session.add(second)
    await db_session.flush()
    await add_pursuit(db_session, second.id, stage="offer")
    await db_session.commit()

    await _move(db_session, {**CALCULATOR, "started_from": origin, "saved_at": "2026-11-10T09:30:00+00:00"})

    [offer] = await _kept(db_session)
    assert offer.pursuit_id is None
    calculator = (await api_client.get("/api/profile/offer")).json()["offer"]
    assert calculator["inputs"] == CALCULATOR["inputs"]
    assert calculator["started_from"] == origin
    assert (await api_client.put("/api/profile/offer", json=CALCULATOR)).status_code == 200


async def test_among_several_roles_the_upgrade_takes_the_one_at_offer(db_session):
    roles = await _roles(db_session)
    second = make_job("n2", company="northwind")
    db_session.add(second)
    await db_session.flush()
    await add_pursuit(db_session, second.id, stage="applied")
    await db_session.commit()

    northwind = {**CALCULATOR["inputs"], "company": "northwind"}
    await _move(db_session, {**CALCULATOR, "inputs": northwind, "started_from": {"company": "northwind", "title": None}})

    [offer] = await _kept(db_session)
    assert (await db_session.get(Pursuit, offer.pursuit_id)).job_id == roles["northwind"]


async def test_an_offer_whose_company_changed_since_its_origin_stays_unattached(api_client, db_session):
    await _roles(db_session)
    # Started from Northwind's role, then changed to Contoso's terms in the calculator.
    await _move(db_session, {**CALCULATOR, "started_from": {"company": "northwind", "title": None}})

    [offer] = await _kept(db_session)
    assert offer.pursuit_id is None
    assert (await api_client.get("/api/profile/offer")).json()["offer"]["inputs"]["company"] == "contoso"


@pytest.mark.parametrize("inputs", [
    {"base": "lots"},
    # Every term is there, but one holds what the offer's reader refuses.
    {**CALCULATOR["inputs"], "vesting": [150, None]},
    {**CALCULATOR["inputs"], "bonus_pct": 2000},
    {**CALCULATOR["inputs"], "vehicle": "phantom"},
    {**CALCULATOR["inputs"], "sign_on": [10_000]},
    {**CALCULATOR["inputs"], "company": "Contoso Ltd"},
    {**CALCULATOR["inputs"], "unknown": 1},
    # Too large for a float: refused, never an error that stops the upgrade.
    {**CALCULATOR["inputs"], "base": 10**400},
])
async def test_the_upgrade_leaves_an_offer_it_cannot_read_where_it_was(db_session, inputs):
    unreadable = {"inputs": inputs, "answered": [], "started_from": None}
    await _move(db_session, unreadable)

    assert await _kept(db_session) == []
    kept = await db_session.get(AppSetting, "stock_offer")
    assert kept is not None and kept.value == unreadable
