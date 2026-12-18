"""The fixture scrubber: what it keeps, what it never writes.

The committed listing fixtures are its output, so the first test is the gate:
a capture committed without going through `scripts.scrub_fixtures` fails here
by name. The rest hold the passes on small tables and pages, each with the
case a plausible broken version would get wrong.
"""

from __future__ import annotations

import html
import json
import re
import shutil
from pathlib import Path
from urllib.parse import unquote

import pytest

from scripts.scrub_fixtures import (
    FIXTURES,
    GTM_PLACEHOLDER,
    ZERO_UUID,
    _same_but_people,
    process,
    prune_table,
    reduce_react_router,
    reduce_sf_detail,
    scrub_text,
)
from tracker.connectors.extract.turbo_stream import decode_turbo_stream


def _fixture_paths(root: Path = FIXTURES) -> list[Path]:
    return sorted(p for p in root.rglob("*") if p.is_file())


def test_every_committed_listing_fixture_is_already_reduced_and_scrubbed():
    stale = [
        path.relative_to(FIXTURES).as_posix()
        for path in _fixture_paths()
        if process(path) != path.read_text(encoding="utf-8")
    ]
    assert stale == [], "run `.venv/bin/python -m scripts.scrub_fixtures` and commit the result"


# The email check reads a fixture the way any consumer could: JSON `\u`
# escapes at any escaping level, HTML entities and percent-encoding decoded
# until nothing changes, so one form nested in another is read too, then a
# plain address pattern. It shares no code with the scrubber, so a scrubber
# that misses a form fails here rather than agreeing with itself.
_UNICODE_ESCAPE = re.compile(r"\\+u([0-9a-fA-F]{4})")
_PLAIN_EMAIL = re.compile(r"[\w.+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})")
_RESERVED = ("example.com", "example.org", "example.net", "example", "invalid", "test")
# `logo@2x.png` is a file name, not an address.
_FILE_ENDINGS = {"png", "jpg", "jpeg", "gif", "svg", "webp", "avif", "ico", "css", "js", "json", "html", "woff2"}


def _decoded(text: str) -> str:
    for _ in range(5):
        decoded = unquote(html.unescape(_UNICODE_ESCAPE.sub(lambda m: chr(int(m.group(1), 16)), text)))
        if decoded == text:
            break
        text = decoded
    return text


def _real_email_domains(text: str) -> set[str]:
    """Domains of the addresses in `text` that are not reserved for examples."""
    return {
        domain.lower()
        for domain in _PLAIN_EMAIL.findall(_decoded(text))
        if domain.rsplit(".", 1)[1].lower() not in _FILE_ENDINGS
        if not any(domain.lower() == r or domain.lower().endswith("." + r) for r in _RESERVED)
    }


def _fixtures_with_real_emails(root: Path) -> dict[str, set[str]]:
    found = {}
    for path in _fixture_paths(root):
        domains = _real_email_domains(path.read_text(encoding="utf-8"))
        if domains:
            found[path.relative_to(root).as_posix()] = domains
    return found


def test_no_listing_fixture_holds_a_real_email_address():
    assert _fixtures_with_real_emails(FIXTURES) == {}, (
        "run `.venv/bin/python -m scripts.scrub_fixtures` and commit the result"
    )


PLANTED = [
    '<a href="mailto:jane.roe@acme-corp.io">jane.roe@acme-corp.io</a>',
    '<a href="https://eur01.safelinks.protection.outlook.com/?url=x&amp;data=05%7C02%7Cjane.roe%40acme-corp.io%7Cabc">x</a>',
    r'<script>self.__next_f.push([1,"{\"creator\":{\"name\":\"Jane Roe\",\"email\":\"jane.roe\u0040acme-corp.io\"}}"])</script>',
    "<p>Write to jane.roe&#64;acme-corp.io or jane&#x40;acme-corp.io.</p>",
]


@pytest.mark.parametrize("planted", PLANTED)
def test_an_address_planted_in_an_html_fixture_fails_the_check_until_scrubbed(tmp_path, planted):
    root = tmp_path / "listings"
    (root / "deel").mkdir(parents=True)
    capture = root / "deel" / "job_5d3636f8.html"
    shutil.copy(FIXTURES / "deel" / "job_5d3636f8.html", capture)
    assert _fixtures_with_real_emails(root) == {}, "the committed capture starts clean"

    page = capture.read_text(encoding="utf-8")
    capture.write_text(page.replace("</body>", planted + "</body>", 1), encoding="utf-8", newline="\n")
    assert _fixtures_with_real_emails(root) == {"deel/job_5d3636f8.html": {"acme-corp.io"}}

    capture.write_text(process(capture, root), encoding="utf-8", newline="\n")
    assert _fixtures_with_real_emails(root) == {}
    assert "jane" not in scrub_text(planted).lower(), "neither the address nor the name is kept"
    assert capture.read_text(encoding="utf-8") == page.replace("</body>", scrub_text(planted) + "</body>", 1), (
        "only the planted text changed"
    )


FORMS = {
    "mailto:jobs@acme-corp.io?subject=Hi": "mailto:contact@example.com?subject=Hi",
    "data=05%7C02%7Cjane.roe%40acme-corp.io%7Cabc": "data=05%7C02%7Ccontact%40example.com%7Cabc",
    r"\u003ejobs@acme-corp.io\u003c": r"\u003econtact@example.com\u003c",
    r"line\njobs@acme-corp.io": r"line\ncontact@example.com",
    "jobs&#64;acme-corp.io": "contact&#64;example.com",
    "jobs&#x40;acme-corp.io": "contact&#x40;example.com",
    r"jobs\u0040acme-corp.io": r"contact\u0040example.com",
    r"jobs\\u0040acme-corp.io": r"contact\\u0040example.com",
    "jobs%40acme-corp%2Eio": "contact%40example.com",
    "jobs%26%2364%3Bacme-corp.io": "contact%26%2364%3Bexample.com",
    "jobs%2540acme-corp.io": "contact%2540example.com",
    r"jobs@acme-corp\u002eio": "contact@example.com",
    "jobs@acme-corp&#46;io": "contact@example.com",
    "data=%7Cjohn%2Edoe%2Bjobs%40acme-corp.io%7C": "data=%7Ccontact%40example.com%7C",
    "john&#46;doe@acme-corp.io": "contact@example.com",
    r"john\u002edoe@acme-corp.io": "contact@example.com",
    "Email jobs@acme-corp.io.": "Email contact@example.com.",
}


@pytest.mark.parametrize(("before", "after"), FORMS.items())
def test_an_address_is_replaced_in_the_form_it_was_written(before, after):
    assert scrub_text(before) == after
    assert scrub_text(after) == after, "a second pass changes nothing"


@pytest.mark.parametrize(("before", "after"), FORMS.items())
def test_the_check_reads_every_form_the_scrubber_rewrites(before, after):
    assert _real_email_domains(before) == {"acme-corp.io"}
    assert _real_email_domains(after) == set()


def test_reserved_addresses_and_lookalikes_are_left_alone():
    kept = (
        'placeholder="You@example.com" pat@fortinet.example a@b.invalid x@y.test',
        "ops@mail.example.org person@example.net",
        "logo@2x is not an address; npm i @scope/pkg@1.2.3; @media screen",
        '<img srcset="logo@2x.png 2x, hero@3x.min.webp 3x" src="icon@2x.svg">',
    )
    for text in kept:
        assert scrub_text(text) == text
        assert _real_email_domains(text) == set()


def test_a_record_carrying_an_email_is_a_person_at_any_escaping_level():
    plain = '{"name":"Jane Roe","email":"jane.roe@acme-corp.io","role":"Recruiter"}'
    assert json.loads(scrub_text(plain)) == {
        "name": "Given Family", "email": "person@example.com", "role": "Recruiter",
    }
    escaped = json.dumps(json.dumps({"firstName": "Jane", "lastName": "Roe", "email": "jane@acme-corp.io"}))
    assert json.loads(json.loads(scrub_text(escaped))) == {
        "firstName": "Given", "lastName": "Family", "email": "person@example.com",
    }
    entity = html.escape(json.dumps({"displayName": "Jane Roe", "email": "jane@acme-corp.io"}), quote=True)
    assert json.loads(html.unescape(scrub_text(entity))) == {
        "displayName": "Given Family", "email": "person@example.com",
    }


@pytest.mark.parametrize("levels", [1, 2])
def test_a_quote_inside_a_name_does_not_end_it(levels):
    text = {"name": 'Jane "JJ" Roe', "email": "jane@acme-corp.io"}
    for _ in range(levels):
        text = json.dumps(text)
    out = scrub_text(text)
    for _ in range(levels):
        out = json.loads(out)
    assert out == {"name": "Given Family", "email": "person@example.com"}


def test_a_person_with_a_nested_object_still_loses_its_name():
    record = (
        '{"name":"Jane Roe","address":{"city":"Oslo"},"team":[{"name":"Platform"}],'
        '"email":"jane@acme-corp.io","manager":{"name":"Ola Nordmann","email":"ola@acme-corp.io"}}'
    )
    assert json.loads(scrub_text(record)) == {
        "name": "Given Family", "address": {"city": "Oslo"}, "team": [{"name": "Platform"}],
        "email": "person@example.com",
        "manager": {"name": "Given Family", "email": "person@example.com"},
    }


def test_a_record_whose_address_is_escaped_twice_is_still_a_person():
    inner = '{"name":"Jane Roe","email":"jane\\u0040acme-corp.io"}'
    out = scrub_text(json.dumps(inner))
    assert json.loads(json.loads(out)) == {"name": "Given Family", "email": "person@example.com"}


def test_an_organisation_naming_its_inbox_keeps_its_name():
    org = '{"@type":"Organization","name":"Acme Corp","email":"jobs@acme-corp.io"}'
    assert json.loads(scrub_text(org)) == {
        "@type": "Organization", "name": "Acme Corp", "email": "contact@example.com",
    }
    listed = '{"@type":["Organization","Thing"],"name":"Acme Corp","email":"jobs@acme-corp.io"}'
    assert json.loads(scrub_text(listed))["name"] == "Acme Corp", "a list of types names no person"
    person = '{"@type":["Person"],"name":"Jane Roe","email":"jane@acme-corp.io"}'
    assert json.loads(scrub_text(person))["name"] == "Given Family"
    no_address = '{"name":"Email","email":false}'
    assert scrub_text(no_address) == no_address, "a field named email is not a person without an address"


def test_container_ids_and_csrf_values_are_replaced_in_any_quoting():
    page = (
        "(window,document,'script','dataLayer','GTM-T4RLV4B');"
        ' src="https://www.googletagmanager.com/ns.html?id=GTM-NHMTHSDB"'
        ' headers : { "X-CSRF-Token" : "6f1c2a0e-1111-2222-3333-444455556666" }'
        r' {\"X-CSRF-Token\" : \"abc-123\"}'
    )
    out = scrub_text(page)
    assert "T4RLV4B" not in out and "NHMTHSDB" not in out and out.count(GTM_PLACEHOLDER) == 2
    assert "6f1c2a0e" not in out and "abc-123" not in out and out.count(ZERO_UUID) == 2
    assert scrub_text(out) == out, "a second pass changes nothing"


def test_a_job_title_that_merely_contains_gtm_is_left_alone():
    """Synopsys lists a "UIGTM-Analytics" role: a title, not a container id."""
    url = "/careers/JobDetail/UIGTM-Analytics-Executive-Director-18377/18377"
    assert scrub_text(url) == url


# A turbo-stream table (`extract.turbo_stream`): index 0 the root, "_N" keys
# name the string at N, values are indices. One posting row whose ATS record
# names its internal title and a hiring team of one person, who is also the
# author (one shared entry), next to a route the adapter does not read.
TABLE = [
    {"_1": 2, "_20": 21},                          # 0 root: loaderData, actionData
    "loaderData",                                  # 1
    {"_3": 4, "_17": 18},                          # 2 loaderData: careers, root
    "careers",                                     # 3
    {"_5": 6, "_15": 16},                          # 4 careers: rows, translations
    "rows",                                        # 5
    [7],                                           # 6
    {"_8": 9, "_10": 11},                          # 7 row: title, job
    "title",                                       # 8
    "Staff Engineer",                              # 9
    "job",                                         # 10
    {"_8": 22, "_12": 13, "_23": 24},              # 11 job: title, hiringTeam, author
    "hiringTeam",                                  # 12
    [14],                                          # 13
    {"_25": 26, "_27": 28, "_29": 30, "_31": 32},  # 14 person
    "translations",                                # 15
    {"_8": 9},                                     # 16 not read by the adapter
    "root",                                        # 17
    {"_8": 33},                                    # 18 another route
    "unused",                                      # 19
    "actionData",                                  # 20
    -7,                                            # 21
    "Staff Engineer II (req 4411, backfill for Ana)",  # 22 the internal title
    "author",                                      # 23
    14,                                            # 24 (unused slot)
    "userId",                                      # 25
    "6a7467c7-ba20-4713-a045-e40a09ed61ed",        # 26
    "firstName",                                   # 27
    "Ana",                                         # 28
    "lastName",                                    # 29
    "Real-Surname",                                # 30
    "email",                                       # 31
    "ana@shopify.com",                             # 32
    "Navigation",                                  # 33
]
# The author is the same person record as the hiring team member.
TABLE[11]["_23"] = 14


def _page(table: list) -> str:
    stream = json.dumps(table, separators=(",", ":")) + "\n"
    return f"<script>window.__reactRouterContext.streamController.enqueue({json.dumps(stream)});</script>"


def test_pruning_keeps_the_route_read_and_never_writes_a_person():
    pruned = prune_table(TABLE, {"loaderData": {"careers": {"rows": None}}})
    flat = json.dumps(pruned)
    for original in ("6a7467c7", "Ana", "Real-Surname", "ana@shopify.com", "backfill for Ana"):
        assert original not in flat, f"{original} was written"
    assert "translations" not in flat and "Navigation" not in flat and "actionData" not in flat
    root = decode_turbo_stream(_page(pruned))
    row = root["loaderData"]["careers"]["rows"][0]
    assert list(root) == ["loaderData"] and list(root["loaderData"]) == ["careers"]
    assert row["title"] == "Staff Engineer", "a public title is not an internal one"
    job = row["job"]
    assert job["title"] == "Internal job title"
    member = job["hiringTeam"][0]
    assert member == {
        "userId": "00000000-0000-4000-8000-000000000001",
        "firstName": "Given", "lastName": "Family", "email": "person@example.com",
    }
    assert job["author"] is member, "one shared record stays one record"


def test_pruning_is_idempotent():
    keep = {"loaderData": {"careers": {"rows": None}}}
    once = prune_table(TABLE, keep)
    assert prune_table(once, keep) == once


def test_a_reduction_that_changes_what_the_adapter_reads_refuses():
    before = {"rows": [{"title": "Staff Engineer", "job": {"hiringTeam": [], "title": "x"}}]}
    _same_but_people(before, {"rows": [{"title": "Staff Engineer", "job": {"hiringTeam": [], "title": "Internal job title"}}]})
    with pytest.raises(ValueError, match="became"):
        _same_but_people(before, {"rows": [{"title": "Staff Engineer (edited)", "job": {"hiringTeam": [], "title": "Internal job title"}}]})
    with pytest.raises(ValueError, match="length changed"):
        _same_but_people(before, {"rows": []})


def test_a_react_router_page_reduces_to_its_route_and_its_links():
    page = '<html><body><a href="/careers/staff-engineer_1">Staff <b>Engineer</b></a><a href="/pricing">Pricing</a>' + _page(TABLE)
    reduced = reduce_react_router(page, "careers", ("rows",), links="/careers/")
    assert '<a href="/careers/staff-engineer_1">Staff Engineer</a>' in reduced
    assert "/pricing" not in reduced
    assert reduce_react_router(reduced, "careers", ("rows",), links="/careers/") == reduced


def test_a_posting_page_keeps_its_microdata_properties_verbatim_and_nothing_else():
    page = (
        "<html><head><script>var gtm='GTM-AAAAAAA';</script></head><body><nav>Menu</nav>"
        '<div itemscope itemtype="http://schema.org/JobPosting"><h1>Chrome heading</h1>'
        '<meta itemprop="datePosted" content="Sat Sep 26 02:00:00 UTC 2026">'
        '<span itemprop="jobLocation" itemscope itemtype="http://schema.org/Place">'
        '<span itemprop="address" itemscope itemtype="http://schema.org/PostalAddress">'
        '<meta itemprop="addressLocality" content="Rochester"></span></span>'
        '<div itemprop="description"><p>About EY</p></div></div></body></html>'
    )
    reduced = reduce_sf_detail(page)
    assert "Menu" not in reduced and "Chrome heading" not in reduced and "GTM-" not in reduced
    assert '<meta itemprop="addressLocality" content="Rochester">' in reduced
    assert '<div itemprop="description"><p>About EY</p></div>' in reduced
    assert reduced.count('itemprop="jobLocation"') == 1, "a nested property is not lifted out"
    assert reduce_sf_detail(reduced) == reduced
    with pytest.raises(ValueError):
        reduce_sf_detail("<html><body>no microdata</body></html>")
