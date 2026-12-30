"""Our dataset says who directory companies are, not only named ones, and a start stays cheap.

A directory company followed by name opens on a profile that shows its employer's
own facts. The rows never touch the levels, and a restart that has nothing new to
claim asks the database once for the roster, not once per fact.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace

import pytest
from sqlalchemy import event, select

from scripts.atlas_completeness import GAPS_FILE
from tracker.company_directory import directory
from tracker.company_discovery import named_companies
from tracker.db.models import CompanyFact, CompanyProfile, TrackedCompany
from tracker.enrich.inventory import CLASSIFIER_SOURCES
from tracker.levels import atlas, identity
from tracker.levels.companies import COMPANIES
from tracker.levels.model import CompanyIdentity
from tracker.platform.datasets import DataFile
from tracker.profiles import store
from tracker.profiles.seed import ensure_company_profile, ensure_company_profiles

#: Whole-word forms a city cell must not hold: it is a place, not an address.
_ADDRESS = re.compile(r"\d|\b(street|avenue|road|suite|floor)\b", re.I)


def _directory_rows() -> dict[str, CompanyIdentity]:
    """The rows of companies the level model does not know."""
    return {s: i for s, i in identity.IDENTITIES.items() if s not in COMPANIES}


def test_directory_companies_have_identity_rows():
    rows = _directory_rows()
    assert rows["phamily"].website == "phamily.com" and rows["phamily"].hq_city == "Cincinnati"
    # A named company the dataset has no levels for yet reads as a directory row.
    waiting = set(json.loads(GAPS_FILE.read_text(encoding="utf-8"))["identity"])
    assert set(rows) - waiting <= set(directory())
    assert not (set(rows) - waiting) & named_companies()


def test_a_new_company_fact_re_levels_no_posting():
    """The levels read `companies.csv`; who a company is must not move their fingerprint."""
    assert DataFile("atlas", "companies.csv") in CLASSIFIER_SOURCES
    assert DataFile("atlas", "company_identity.csv") not in CLASSIFIER_SOURCES


def test_a_directory_row_states_a_fact_and_says_where_it_came_from():
    dates = {row["company"]: row["as_of"] for row in atlas.read_rows(atlas.IDENTITY)}
    for slug, row in _directory_rows().items():
        assert any((row.website, row.hq_city, row.headcount, row.year_founded, row.listed is not None)), slug
        assert row.basis == "employer_published" and dates[slug], slug
        assert row.display_name is None, f"{slug}: the directory owns the name"


def test_a_directory_cell_has_the_form_the_profile_shows():
    for slug, row in _directory_rows().items():
        assert row.website is None or re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", row.website), slug
        assert row.hq_city is None or (len(row.hq_city) <= 64 and not _ADDRESS.search(row.hq_city)), slug
        assert bool(row.ticker) <= (row.listed is True), slug


#: Hosts that serve many companies: a page there is a tool's or a store's, not a company's own site.
_PLATFORMS = ("slack.com", "notion.site", "notion.so", "wixsite.com", "squarespace.com", "webflow.io",
              "linktr.ee", "carrd.co", "myshopify.com", "github.io", "facebook.com", "linkedin.com")
#: A first label that names a tool, a region or a help desk of a site rather than the company.
_SERVICE = re.compile(r"(app|my|get|site|global|international|consumercare|support|help|careers?|jobs?|talent"
                      r"|en|us|usa|uk|eu|de|nl|se)\.[^.]+\.[a-z]+")


def test_a_directory_website_is_the_companys_own_main_address():
    for slug, row in _directory_rows().items():
        if row.website is None:
            continue
        assert not row.website.endswith(tuple(f".{host}" for host in _PLATFORMS) + _PLATFORMS), (slug, row.website)
        assert not _SERVICE.fullmatch(row.website) or slug in _OWN_SUBDOMAIN, (slug, row.website)


#: Companies whose main address does begin with such a label.
_OWN_SUBDOMAIN = frozenset({"m3usa"})


@pytest.fixture
def dataset(monkeypatch):
    rows = {f"acme-{n}": CompanyIdentity(f"acme-{n}", website=f"acme{n}.test", hq_city="Oslo", headcount=100 + n)
            for n in range(20)}
    monkeypatch.setattr("tracker.profiles.seed.identity_for", rows.get)
    return rows


async def _seed(session) -> tuple[list[str], int]:
    """The companies a start changed, and how many times it read `company_fact` by our source."""
    asked = []
    connection = (await session.connection()).sync_connection

    def note(_conn, _cursor, statement, parameters, _context, _many):
        # The resolver's own read of a company's claims names every source of ours.
        if "FROM company_fact" in statement and "roleband" in str(parameters) and "blueprint" not in str(parameters):
            asked.append(statement)

    event.listen(connection, "before_cursor_execute", note)
    try:
        changed = await ensure_company_profiles(session)
        await session.flush()
    finally:
        event.remove(connection, "before_cursor_execute", note)
    return changed, len(asked)


@pytest.mark.asyncio
async def test_a_followed_directory_company_shows_its_facts_and_a_start_asks_once(db_session, dataset):
    db_session.add_all([TrackedCompany(slug=slug, display=slug.title(), source="directory") for slug in dataset])
    await db_session.flush()

    changed, asked = await _seed(db_session)
    assert set(dataset) <= set(changed)
    assert asked == 1
    profile = await db_session.get(CompanyProfile, "acme-3")
    assert (profile.website, profile.hq_city, profile.headcount) == ("acme3.test", "Oslo", 103)
    assert profile.field_meta["website"]["source"] == "roleband"

    changed, asked = await _seed(db_session)
    assert not set(dataset) & set(changed)
    assert asked == 1


async def _values(session, slug: str) -> tuple:
    profile = await session.get(CompanyProfile, slug)
    return profile.website, profile.hq_city, profile.headcount, profile.is_public, profile.ticker


async def _claims(session, slug: str, field: str) -> list:
    rows = await session.scalars(
        select(CompanyFact).where(CompanyFact.company_slug == slug, CompanyFact.field == field)
        .order_by(CompanyFact.observed_at))
    return [row.value["v"] for row in rows]


@pytest.mark.asyncio
async def test_a_fact_that_changes_and_changes_back_is_claimed_once_each_time(db_session, dataset):
    db_session.add(TrackedCompany(slug="acme-3", display="Acme", source="directory"))
    await db_session.flush()
    await _seed(db_session)
    first = dataset["acme-3"]
    for row, cities in ((replace(first, hq_city="Bergen"), ["Oslo", "Bergen"]), (first, ["Oslo", "Bergen", "Oslo"])):
        dataset["acme-3"] = row
        assert (await _seed(db_session))[0] == ["acme-3"]
        # The next start finds the newest claim, not the first one, and adds nothing.
        assert (await _seed(db_session))[0] == []
        assert await _claims(db_session, "acme-3", "hq_city") == cities
        assert (await db_session.get(CompanyProfile, "acme-3")).hq_city == row.hq_city


@pytest.mark.parametrize("alone", [False, True], ids=["at-a-start", "one-company"])
@pytest.mark.asyncio
async def test_an_emptied_cell_or_a_removed_row_withdraws_its_facts(db_session, dataset, alone):
    async def seed() -> bool:
        if alone:
            return await ensure_company_profile(db_session, "acme-3", "Acme")
        return "acme-3" in (await _seed(db_session))[0]

    db_session.add(TrackedCompany(slug="acme-3", display="Acme", source="directory"))
    await db_session.flush()
    dataset["acme-3"] = replace(dataset["acme-3"], listed=True, ticker="ACM", exchange="NYSE")
    assert await seed()
    assert await _values(db_session, "acme-3") == ("acme3.test", "Oslo", 103, True, "ACM")

    dataset["acme-3"] = replace(dataset["acme-3"], website=None, headcount=None)
    assert await seed()
    assert await _values(db_session, "acme-3") == (None, "Oslo", None, True, "ACM")

    del dataset["acme-3"]
    assert await seed()
    assert await _values(db_session, "acme-3") == (None, None, None, None, None)
    assert (await db_session.get(CompanyProfile, "acme-3")).display_name == "Acme"
    assert not await seed()


@pytest.mark.asyncio
async def test_a_removed_row_leaves_the_blueprints_word_and_a_persons_pin(db_session, monkeypatch):
    row = CompanyIdentity("nvidia", display_name="Nvidia", listed=True, ticker="NVDA", website="nvidia.test", hq_city="Oslo")
    monkeypatch.setattr("tracker.profiles.seed.identity_for", {"nvidia": row}.get)
    await ensure_company_profile(db_session, "nvidia", "Nvidia")
    await store.record_fact(db_session, "nvidia", "website", "mine.test", "manual")
    monkeypatch.setattr("tracker.profiles.seed.identity_for", {}.get)
    await ensure_company_profile(db_session, "nvidia", "Nvidia")
    await db_session.flush()
    assert await _values(db_session, "nvidia") == ("mine.test", None, None, True, "NVDA")
    assert (await db_session.get(CompanyProfile, "nvidia")).display_name == "Nvidia"
