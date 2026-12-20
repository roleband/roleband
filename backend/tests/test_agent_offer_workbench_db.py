"""An assistant works through an application's offer: `offer.compare` reads it
through the Pipeline's comparison, and `offer.notes.patch` drafts its notes
(docs/decisions/0056-an-assistant-drafts-offer-notes.md).

Over real ASGI against Postgres, with offers recorded through the dashboard's
own routes. The read is held to `GET /api/offers`, so it fails on a figure
either side reads differently; the write is held to what the person sees
afterwards and to the Activity row that lets them put their notes back.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from tests.factories import add_pursuit, make_job
from tracker.agents.config import AgentAccessConfig, set_agent_access
from tracker.agents.operations import offer as operation
from tracker.agents.operations.offer import OFFER_NOTES_PATCH
from tracker.agents.operations.workspace import ensure_workspace_id
from tracker.api.agent_operations import IDEMPOTENCY_KEY_HEADER, PREFIX
from tracker.db.models import AgentActivity, CommandReceipt, Pursuit, PursuitOffer

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("no_escape")]

READ = datetime(2026, 11, 2, tzinfo=UTC)
TERMS = {
    "company": "northwind", "listed": True, "base": 200_000, "bonus_pct": 10, "vehicle": "rsu",
    "grant_unit": "dollars", "grant": 400_000, "strike": None, "price": None, "vesting": [25, 25, 25, 25],
    "sign_on": [None, 50_000],
}
KEY = "idk_" + "a" * 32


def _key(n: int) -> str:
    return "idk_" + f"{n:032x}"


@pytest_asyncio.fixture
async def roles(db_session, api_client, scratch_scope) -> dict[str, int]:
    """Three applications at Offer. Northwind's posting states a yearly base
    band and the role has an estimate; Contoso's states nothing and has none,
    and its offer leaves the bonus blank. Initech's has no offer."""
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=True))
    await ensure_workspace_id(db_session)
    northwind = make_job(
        "n1", company="northwind", disclosed_base_min=180_000, disclosed_base_max=220_000,
        disclosed_currency="USD", disclosed_pay_basis="base", disclosed_pay_period="year", structured_at=READ,
        level_basis="stated", comp_low=260_000, comp_median=300_000, comp_high=360_000,
        comp_base_low=190_000, comp_base_median=210_000, comp_base_high=230_000, comp_provenance="measured",
    )
    contoso = make_job("c1", company="contoso", structured_at=READ, level_basis="stated")
    initech = make_job("i1", company="initech", structured_at=READ, level_basis="stated")
    db_session.add_all([northwind, contoso, initech])
    await db_session.flush()
    for job in (northwind, contoso, initech):
        await add_pursuit(db_session, job.id, stage="offer")
    await db_session.commit()
    for job, terms in ((northwind, TERMS), (contoso, {**TERMS, "company": "contoso", "bonus_pct": None})):
        response = await api_client.put(
            f"/api/jobs/{job.id}/pursuit/offer",
            json={"revision": 0, "terms": terms, "currency": "USD", "notes": "Mine: ask about remote"},
        )
        assert response.status_code == 200, response.text
    return {"northwind": northwind.id, "contoso": contoso.id, "initech": initech.id}


async def _compare(api_client, job_id: int) -> tuple[int, dict[str, Any]]:
    response = await api_client.get(f"{PREFIX}/offers/{job_id}")
    return response.status_code, response.json()


async def _notes(api_client, job_id: int, body: dict[str, Any], *, key: str = KEY) -> tuple[int, dict[str, Any]]:
    response = await api_client.patch(f"{PREFIX}/offers/{job_id}/notes", json=body, headers={IDEMPOTENCY_KEY_HEADER: key})
    return response.status_code, response.json()


async def _dashboard(api_client, job_id: int) -> dict[str, Any]:
    offers = (await api_client.get("/api/offers")).json()["offers"]
    return next(offer for offer in offers if offer["role"] and offer["role"]["job_id"] == job_id)


def _refs(body: dict[str, Any]) -> dict[str, float]:
    return {figure["ref"]: figure["value"] for figure in body["data"]["figures"]}


async def _share(db_session, **choices: str) -> None:
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=True, categories=choices))
    await db_session.commit()


async def _stored_notes(db_session, job_id: int) -> tuple[str | None, int]:
    async with async_sessionmaker(db_session.bind, expire_on_commit=False)() as session:
        offer = await session.scalar(
            select(PursuitOffer).join(Pursuit, Pursuit.id == PursuitOffer.pursuit_id).where(Pursuit.job_id == job_id)
        )
        assert offer is not None
        return offer.notes, offer.revision


# --- the read --------------------------------------------------------------------


async def test_the_read_is_the_pipelines_comparison_with_stated_and_estimated_pay_apart(api_client, roles):
    status, body = await _compare(api_client, roles["northwind"])
    assert status == 200, body
    data, shown = body["data"], await _dashboard(api_client, roles["northwind"])

    assert {key: data[key] for key in ("offer", "stated", "estimated")} == {
        key: shown["comparison"][key] for key in ("offer", "stated", "estimated")
    }
    assert data["revision"] == shown["revision"]
    assert data["role"] == {"title": shown["role"]["title"], "company": "northwind"}
    assert data["stated"]["status"] == "compared" and data["estimated"]["status"] == "compared"


async def test_every_figure_has_a_ref_named_by_its_evidence(api_client, roles):
    job = roles["northwind"]
    _, body = await _compare(api_client, job)
    source = body["data"]["estimated"]["source"]
    refs = _refs(body)

    assert refs[f"offer:{job}:base"] == 200_000
    assert refs[f"offer:{job}:bonus"] == 20_000
    assert refs[f"offer:{job}:equity"] == 100_000
    assert refs[f"offer:{job}:total"] == 320_000
    # The sign-on is read from the terms as typed: a second year without a first.
    assert refs[f"offer:{job}:sign_on_year_2"] == 50_000
    assert f"offer:{job}:sign_on_year_1" not in refs
    # The posting's band and the estimate never share a ref.
    assert [refs[f"job:{job}:stated:base:{point}"] for point in ("low", "middle", "high")] == [180_000, 200_000, 220_000]
    assert refs[f"job:{job}:estimate:{source}:base:middle"] == 210_000
    assert refs[f"job:{job}:estimate:{source}:total:high"] == 360_000
    periods = {figure["ref"]: figure["period"] for figure in body["data"]["figures"]}
    assert periods[f"offer:{job}:base"] == "year" and periods[f"offer:{job}:sign_on_year_2"] is None
    assert periods[f"job:{job}:stated:base:high"] == "year"
    evidence = {figure["ref"]: figure["evidence"] for figure in body["data"]["figures"]}
    assert evidence[f"job:{job}:stated:base:high"] == "stated"
    assert evidence[f"job:{job}:estimate:{source}:base:high"] == "estimated"


async def test_missing_evidence_says_why_and_cites_nothing_it_lacks(api_client, roles):
    job = roles["contoso"]
    status, body = await _compare(api_client, job)
    assert status == 200, body
    data = body["data"]

    assert data["stated"]["status"] == "not_stated"
    assert data["estimated"]["status"] == "no_estimate"
    # A blank bonus is not given: no bonus and no total, never a zero.
    assert data["offer"]["bonus"] is None and data["offer"]["total"] is None
    assert {figure["evidence"] for figure in data["figures"]} == {"offer"}
    assert f"offer:{job}:bonus" not in _refs(body) and f"offer:{job}:total" not in _refs(body)
    assert 0 not in _refs(body).values()


async def test_a_band_the_posting_does_not_call_base_or_total_has_no_ref(api_client, roles, db_session):
    unclear = make_job(
        "u1", company="umbrella", disclosed_base_min=180_000, disclosed_base_max=220_000,
        disclosed_currency="USD", disclosed_pay_basis=None, disclosed_pay_period="year", structured_at=READ,
        level_basis="stated",
    )
    db_session.add(unclear)
    await db_session.flush()
    await add_pursuit(db_session, unclear.id, stage="offer")
    await db_session.commit()
    recorded = await api_client.put(
        f"/api/jobs/{unclear.id}/pursuit/offer",
        json={"revision": 0, "terms": {**TERMS, "company": "umbrella"}, "currency": "USD"},
    )
    assert recorded.status_code == 200, recorded.text

    status, body = await _compare(api_client, unclear.id)
    assert status == 200, body
    assert body["data"]["stated"]["status"] == "basis_unclear"
    assert body["data"]["stated"]["ref"] is None
    assert all(figure["evidence"] != "stated" for figure in body["data"]["figures"])
    status, refused = await _notes(api_client, unclear.id, {
        "if_revision": body["data"]["revision"], "notes": f"Under the band [job:{unclear.id}:stated:base:high]",
    })
    assert (status, refused["error"]["code"]) == (422, "invalid_input")


async def test_an_on_target_band_is_cited_as_on_target_and_read_as_the_pipeline_reads_it(api_client, roles, db_session):
    seller = make_job(
        "s1", company="umbrella", title="Enterprise Account Executive", family="sales_business_development",
        description_text="Enterprise Account Executive\n\nThe On Target Earnings (OTE) range for this role is "
                         "$250,000 - $300,000.\n",
        disclosed_base_min=250_000, disclosed_base_max=300_000, disclosed_currency="USD", disclosed_pay_basis="total",
        disclosed_pay_period="year", disclosed_snippet="$250,000 - $300,000", structured_at=READ, level_basis="stated",
    )
    db_session.add(seller)
    await db_session.flush()
    await add_pursuit(db_session, seller.id, stage="offer")
    await db_session.commit()
    recorded = await api_client.put(
        f"/api/jobs/{seller.id}/pursuit/offer",
        json={"revision": 0, "terms": {**TERMS, "company": "umbrella", "base": 160_000, "bonus_pct": 75},
              "currency": "USD"},
    )
    assert recorded.status_code == 200, recorded.text

    status, body = await _compare(api_client, seller.id)
    assert status == 200, body
    assert body["data"]["stated"] == (await _dashboard(api_client, seller.id))["comparison"]["stated"]
    assert body["data"]["stated"]["measure"]["offer"] == 280_000
    assert _refs(body)[f"job:{seller.id}:stated:on_target:high"] == 300_000


async def test_a_band_paid_per_an_unclear_period_has_no_ref(api_client, roles, db_session):
    unclear = make_job(
        "p1", company="globex", disclosed_base_min=180_000, disclosed_base_max=220_000,
        disclosed_currency="USD", disclosed_pay_basis="base", disclosed_pay_period="unclear", structured_at=READ,
        level_basis="stated",
    )
    db_session.add(unclear)
    await db_session.flush()
    await add_pursuit(db_session, unclear.id, stage="offer")
    await db_session.commit()
    recorded = await api_client.put(
        f"/api/jobs/{unclear.id}/pursuit/offer",
        json={"revision": 0, "terms": {**TERMS, "company": "globex"}, "currency": "USD"},
    )
    assert recorded.status_code == 200, recorded.text

    status, body = await _compare(api_client, unclear.id)
    assert status == 200, body
    # The band is still there to read, with why it is not compared.
    assert body["data"]["stated"]["status"] == "period_differs"
    assert body["data"]["stated"]["measure"]["high"] == 220_000
    assert body["data"]["stated"]["ref"] is None
    assert all(figure["evidence"] != "stated" for figure in body["data"]["figures"])


async def test_an_application_with_no_offer_or_a_role_with_no_pursuit_is_not_found(api_client, roles, db_session):
    status, body = await _compare(api_client, roles["initech"])
    assert (status, body["error"]["code"]) == (404, "not_found")

    stray = make_job("s1", company="stray", structured_at=READ)
    db_session.add(stray)
    await db_session.commit()
    status, body = await _compare(api_client, stray.id)
    assert (status, body["error"]["code"]) == (404, "not_found")


async def test_a_pursuit_removed_while_the_offer_is_read_is_not_found(
    api_client, roles, db_session, monkeypatch
):
    read = operation.read_application_offer
    job = roles["initech"]

    async def removed_first(session, opportunity_id):
        # The role is dropped from the Pipeline after the pursuit was found.
        pursuit = (await session.execute(select(Pursuit).where(Pursuit.job_id == opportunity_id))).scalar_one()
        await session.delete(pursuit)
        await session.flush()
        return await read(session, opportunity_id)

    monkeypatch.setattr(operation, "read_application_offer", removed_first)
    status, body = await _compare(api_client, job)
    assert (status, body["error"]["code"]) == (404, "not_found")


# --- the notes ------------------------------------------------------------------


async def test_notes_cite_figures_and_land_where_the_person_reads_them(api_client, roles, db_session):
    job = roles["northwind"]
    _, read = await _compare(api_client, job)
    notes = f"Ask for base at the posted top [job:{job}:stated:base:high]; ours is [offer:{job}:base]."

    status, body = await _notes(api_client, job, {"if_revision": read["data"]["revision"], "notes": notes})
    assert status == 200, body
    assert body["data"]["notes"] == notes
    assert body["data"]["revision"] > read["data"]["revision"]
    shown = await _dashboard(api_client, job)
    assert (shown["notes"], shown["revision"]) == (notes, body["data"]["revision"])
    # The terms stay as the person recorded them.
    assert shown["terms"] == read["data"]["terms"]

    async with async_sessionmaker(db_session.bind, expire_on_commit=False)() as session:
        row = (await session.scalars(select(AgentActivity).order_by(AgentActivity.id.desc()).limit(1))).one()
    assert row.operation == "offer.notes.patch"
    assert row.subject["topic"] == "offer.noted" and row.subject["company"] == "northwind"
    # The person's own notes are kept on the row, to put back.
    assert row.changes == [{"field": "notes", "before": "Mine: ask about remote", "after": notes}]


async def test_the_operations_own_example_cites_refs_the_read_answers(api_client, roles):
    job = roles["northwind"]
    _, read = await _compare(api_client, job)
    [example] = OFFER_NOTES_PATCH.examples
    notes = example["notes"].replace(str(example["opportunity_id"]), str(job))

    status, body = await _notes(api_client, job, {"if_revision": read["data"]["revision"], "notes": notes})
    assert status == 200, body


async def test_a_note_written_against_an_old_revision_is_refused_and_changes_nothing(api_client, roles, db_session):
    job = roles["northwind"]
    _, read = await _compare(api_client, job)
    revision = read["data"]["revision"]
    moved = await api_client.patch(
        f"/api/jobs/{job}/pursuit/offer", json={"revision": revision, "notes": "The person changed them"},
    )
    assert moved.status_code == 200, moved.text

    status, body = await _notes(api_client, job, {"if_revision": revision, "notes": "Drafted from an old read"})
    assert (status, body["error"]["code"]) == (409, "revision_conflict")
    assert body["error"]["details"]["current_revision"] == moved.json()["offer"]["revision"]
    assert body["error"]["next_actions"] == [{"operation": "offer.compare", "arguments": {"opportunity_id": job}}]
    assert (await _stored_notes(db_session, job))[0] == "The person changed them"


async def test_a_note_citing_a_figure_the_offer_does_not_answer_is_refused(api_client, roles, db_session):
    job = roles["contoso"]
    _, read = await _compare(api_client, job)
    before = await _stored_notes(db_session, job)

    status, body = await _notes(api_client, job, {
        "if_revision": read["data"]["revision"],
        "notes": f"Base [offer:{job}:base] is under the band [job:{job}:stated:base:high] [offer:{job}:totl]",
    })
    assert (status, body["error"]["code"]) == (422, "invalid_input")
    assert body["error"]["details"]["refs"] == [f"job:{job}:stated:base:high", f"offer:{job}:totl"]
    assert await _stored_notes(db_session, job) == before


async def test_null_clears_the_notes_and_a_replay_writes_once(api_client, roles, db_session):
    job = roles["northwind"]
    _, read = await _compare(api_client, job)
    body = {"if_revision": read["data"]["revision"], "notes": None}

    status, first = await _notes(api_client, job, body)
    assert status == 200, first
    status, again = await _notes(api_client, job, body)
    assert status == 200 and again["meta"]["replayed"] is True
    assert await _stored_notes(db_session, job) == (None, first["data"]["revision"])


async def test_removing_an_offer_takes_its_notes_writes_receipts_and_activity_and_no_other(api_client, roles, db_session):
    northwind, contoso = roles["northwind"], roles["contoso"]
    for job, key in ((northwind, "notes-northwind"), (contoso, "notes-contoso")):
        _, read = await _compare(api_client, job)
        status, body = await _notes(api_client, job, {"if_revision": read["data"]["revision"], "notes": f"Ask {job} for more"},
                                    key=key)
        assert status == 200, body
    revision = (await _dashboard(api_client, northwind))["revision"]
    # A row whose subject names no opportunity is found through its write's receipt.
    async with async_sessionmaker(db_session.bind, expire_on_commit=False)() as session:
        for row in (await session.scalars(select(AgentActivity).where(AgentActivity.operation == "offer.notes.patch"))):
            row.subject = {key: value for key, value in row.subject.items() if key != "opportunity_id"}
        await session.commit()

    response = await api_client.delete(f"/api/jobs/{northwind}/pursuit/offer", params={"revision": revision})
    assert response.status_code == 200, response.text

    async with async_sessionmaker(db_session.bind, expire_on_commit=False)() as session:
        kept = (await session.scalars(
            select(CommandReceipt.result).where(CommandReceipt.operation == "offer.notes.patch")
        )).all()
        rows = (await session.scalars(
            select(AgentActivity).where(AgentActivity.operation == "offer.notes.patch", AgentActivity.kind == "change")
        )).all()
    # The other role's offer keeps its record; the removed one keeps none.
    assert [receipt["opportunity_id"] for receipt in kept] == [contoso]
    assert len(rows) == 1 and f"Ask {contoso}" in str(rows[0].changes)
    assert not any(f"Ask {northwind}" in str(row.changes) for row in rows)
    # Its key no longer replays the removed notes: the write runs anew, on no offer.
    status, again = await _notes(api_client, northwind, {"if_revision": revision, "notes": f"Ask {northwind} for more"},
                                 key="notes-northwind")
    assert status == 404, again
    assert f"Ask {northwind}" not in str(again)


async def test_a_note_postgres_cannot_store_is_invalid_input(api_client, roles, db_session):
    job = roles["northwind"]
    _, read = await _compare(api_client, job)
    status, body = await _notes(api_client, job, {"if_revision": read["data"]["revision"], "notes": "a\u0000b"})
    assert (status, body["error"]["code"]) == (422, "invalid_input")
    assert (await _stored_notes(db_session, job))[0] == "Mine: ask about remote"


async def test_the_write_takes_notes_only(api_client, roles):
    job = roles["northwind"]
    _, read = await _compare(api_client, job)
    status, body = await _notes(api_client, job, {
        "if_revision": read["data"]["revision"], "notes": "x", "terms": {**TERMS, "base": 1},
    })
    assert (status, body["error"]["code"]) == (422, "invalid_input")
    assert (await _dashboard(api_client, job))["terms"]["base"] == 200_000


async def test_a_note_on_an_application_with_no_offer_is_not_found(api_client, roles):
    status, body = await _notes(api_client, roles["initech"], {"if_revision": 1, "notes": "x"})
    assert (status, body["error"]["code"]) == (404, "not_found")


# --- what the person keeps back ---------------------------------------------------


@pytest.mark.parametrize("category", ["offer", "private_pursuit"])
async def test_an_offer_or_pursuits_kept_back_refuse_both_and_carry_no_figure(api_client, roles, db_session, category):
    job = roles["northwind"]
    _, read = await _compare(api_client, job)
    await _share(db_session, **{category: "not_shared"})

    for status, body in (
        await _compare(api_client, job),
        await _notes(api_client, job, {"if_revision": read["data"]["revision"], "notes": "x"}),
    ):
        assert (status, body["error"]["code"]) == (403, "category_disabled")
        assert body["error"]["details"]["category"] == category
        assert "200000" not in str(body)
    assert (await _stored_notes(db_session, job))[0] == "Mine: ask about remote"
    # Discovery says so before any call: neither is offered while either category is kept back.
    unavailable = (await api_client.get(f"{PREFIX}/capabilities")).json()["data"]["unavailable_by_reason"]
    assert {"offer.compare", "offer.notes.patch"} <= set(unavailable["category_disabled"])


async def test_estimates_kept_back_leave_the_estimate_out_and_cannot_be_cited(api_client, roles, db_session):
    job = roles["northwind"]
    _, full = await _compare(api_client, job)
    source = full["data"]["estimated"]["source"]
    await _share(db_session, market_statistic="not_shared")

    status, body = await _compare(api_client, job)
    assert status == 200, body
    assert "estimated" not in body["data"]
    assert {figure["evidence"] for figure in body["data"]["figures"]} == {"offer", "stated"}
    assert "market_statistic" not in body["meta"]["data_classes"]

    status, refused = await _notes(api_client, job, {
        "if_revision": body["data"]["revision"], "notes": f"Above the estimate [job:{job}:estimate:{source}:base:middle]",
    })
    assert (status, refused["error"]["code"]) == (422, "invalid_input")


async def test_postings_kept_back_leave_the_role_and_its_band_out_of_reads_and_replays(api_client, roles, db_session):
    job = roles["northwind"]
    _, read = await _compare(api_client, job)
    write = {"if_revision": read["data"]["revision"], "notes": f"Base [offer:{job}:base]"}
    status, written = await _notes(api_client, job, write)
    assert status == 200 and written["data"]["role"]["company"] == "northwind"
    await _share(db_session, public_posting="not_shared")

    status, body = await _compare(api_client, job)
    assert status == 200, body
    # The replay answers from the receipt, which kept the role and the band.
    status, replay = await _notes(api_client, job, write)
    assert status == 200 and replay["meta"]["replayed"] is True
    for data in (body["data"], replay["data"]):
        assert "role" not in data and "stated" not in data
        assert all(figure["evidence"] != "stated" for figure in data["figures"])
        # The terms name their company, which is the offer's; the posting's title is not in the answer.
        assert written["data"]["role"]["title"] not in str(data)
    assert {figure["evidence"] for figure in replay["data"]["figures"]} == {"offer", "estimated"}


@pytest.mark.parametrize(
    ("access", "setting"),
    [
        (AgentAccessConfig(enabled=True, allow_writes=False), "agent_access.allow_writes"),
        (AgentAccessConfig(enabled=True, allow_writes=True, groups={"tracking_progress": "off"}),
         "agent_access.groups.tracking_progress"),
    ],
    ids=["writes-off", "group-off"],
)
async def test_writes_or_tracking_progress_off_refuse_the_notes(api_client, roles, db_session, access, setting):
    job = roles["northwind"]
    _, read = await _compare(api_client, job)
    await set_agent_access(db_session, access)
    await db_session.commit()

    status, body = await _notes(api_client, job, {"if_revision": read["data"]["revision"], "notes": "x"})
    assert (status, body["error"]["code"]) == (403, "writes_disabled")
    assert body["error"]["details"]["setting"] == setting
    assert (await _stored_notes(db_session, job))[0] == "Mine: ask about remote"
    # Reading stays open while writes are off.
    assert (await _compare(api_client, job))[0] == 200
