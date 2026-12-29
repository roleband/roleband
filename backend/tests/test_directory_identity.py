"""Our dataset says who directory companies are, not only named ones, and a start stays cheap.

A directory company followed by name opens on a profile that shows its employer's
own facts. The rows never touch the levels, and a restart that has nothing new to
claim asks the database once for the roster, not once per fact.
"""

from __future__ import annotations

import re

import pytest
from sqlalchemy import event, select

from tracker.company_directory import directory
from tracker.company_discovery import named_companies
from tracker.db.models import CompanyFact, CompanyProfile, TrackedCompany
from tracker.enrich.inventory import CLASSIFIER_SOURCES
from tracker.levels import atlas, identity
from tracker.levels.companies import COMPANIES
from tracker.levels.model import CompanyIdentity
from tracker.platform.datasets import DataFile
from tracker.profiles.seed import ensure_company_profiles

#: Whole-word forms a city cell must not hold: it is a place, not an address.
_ADDRESS = re.compile(r"\d|\b(street|avenue|road|suite|floor)\b", re.I)


def _directory_rows() -> dict[str, CompanyIdentity]:
    """The rows of companies the level model does not know."""
    return {s: i for s, i in identity.IDENTITIES.items() if s not in COMPANIES}


def test_directory_companies_have_identity_rows():
    rows = _directory_rows()
    assert rows["phamily"].website == "phamily.com" and rows["phamily"].hq_city == "Cincinnati"
    assert set(rows) <= set(directory())
    assert not set(rows) & named_companies()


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
        assert row.website is None or not row.website.startswith("www."), slug
        assert row.hq_city is None or (len(row.hq_city) <= 64 and not _ADDRESS.search(row.hq_city)), slug
        assert bool(row.ticker) <= (row.listed is True), slug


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
        if "FROM company_fact" in statement and "roleband" in str(parameters):
            asked.append(statement)

    event.listen(connection, "before_cursor_execute", note)
    try:
        changed = await ensure_company_profiles(session)
        await session.flush()
    finally:
        event.remove(connection, "before_cursor_execute", note)
    return changed, len(asked)


@pytest.mark.asyncio
async def test_a_followed_directory_company_shows_its_facts_and_a_restart_asks_once(db_session, dataset):
    db_session.add_all([TrackedCompany(slug=slug, display=slug.title(), source="directory") for slug in dataset])
    await db_session.flush()

    changed, _ = await _seed(db_session)
    assert set(dataset) <= set(changed)
    profile = await db_session.get(CompanyProfile, "acme-3")
    assert (profile.website, profile.hq_city, profile.headcount) == ("acme3.test", "Oslo", 103)
    assert profile.field_meta["website"]["source"] == "roleband"

    changed, asked = await _seed(db_session)
    assert not set(dataset) & set(changed)
    assert asked == 1

    # A fact the dataset changes is claimed again, once, beside the one it replaces.
    dataset["acme-3"] = CompanyIdentity("acme-3", website="acme3.test", hq_city="Bergen", headcount=103)
    changed, _ = await _seed(db_session)
    assert changed == ["acme-3"]
    claims = (await db_session.scalars(
        select(CompanyFact).where(CompanyFact.company_slug == "acme-3", CompanyFact.field == "hq_city"))).all()
    assert sorted(c.value["v"] for c in claims) == ["Bergen", "Oslo"]
    assert (await db_session.get(CompanyProfile, "acme-3")).hq_city == "Bergen"
