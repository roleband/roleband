"""Signed dataset editions: what is taken, held, refused, given up and never asked for.

- Only an edition a trusted key signed under its own id is ever used, and never an older one.
- One this version cannot read is refused; one that moved too far waits for a yes.
- A withdrawn, damaged or unreadable edition falls back, once.
- A stop at any point leaves the edition in use whole.
- Without data keys, or with update checks off, no request is sent.

Every key is made here, and GitHub is a fake that logs each request.
"""

from __future__ import annotations

import base64
import contextlib
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import fields
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ed25519

from tests.data_editions import (
    NOW,
    REPOSITORY,
    Publisher,
    edition_id,
    noted,
    shipped_files,
    without_rows,
)
from tracker.dataset_contract.rules import SCHEMAS
from tracker.dataset_editions import examine, manifest
from tracker.dataset_editions import store as stores
from tracker.dataset_editions.client import AUTOMATIC_INTERVAL, Result, check
from tracker.dataset_editions.manifest import EditionId, Trust, read_trust, verify
from tracker.dataset_editions.store import (
    SHIPPED_COPY,
    Held,
    InUse,
    NotExamined,
    Refusal,
    State,
    Store,
    read_edition,
)
from tracker.platform.private_records import load, save
from tracker.platform.releases import ReleaseError
from tracker.platform.windows_release import Identity, is_important, sign_important, verify_offer

E1, E2, E3, E4 = "2026.12.01.1", "2026.12.02.1", "2026.12.03.1", "2026.12.04.1"
SMALL = {"atlas/rungs.csv": b"company,code\ngoogle,L3\n", "atlas/companies.csv": b"slug\ngoogle\n",
         "benefits/observations.jsonl": b'{"company": "google"}\n'}
CODE = "abc1234"


def small(text: str) -> dict[str, bytes]:
    return {**SMALL, "atlas/companies.csv": text.encode()}


def good(_folder: Path, _current: Path | None = None) -> examine.Report:
    return examine.Report()


def readable(_folder: Path) -> tuple[str, ...]:
    return ()


@pytest.fixture
def github() -> Publisher:
    return Publisher()


@pytest.fixture
def store(tmp_path) -> Store:
    return Store(tmp_path / "datasets")


def ask(store: Store, github: Publisher, *, trust: Trust | None | str = "its own", **options) -> Result:
    options = {"allowed": True, "manual": True, "bundled": None, "schemas": SCHEMAS, "code": CODE, "now": NOW,
               "examine": good, **options}
    return check(store, github.trust if trust == "its own" else trust, transport=github.transport, **options)


def start(store: Store, github: Publisher, **options) -> InUse:
    options = {"bundled": None, "code": CODE, "contract": readable, **options}
    return store.settle(options.pop("trust", github.trust), **options)


def say_yes(store: Store, github: Publisher, edition: str, now: float = NOW) -> None:
    store.take_held(edition_id(edition), github.trust, now=now)


def contents(folder: Path) -> dict[str, bytes]:
    return {path.relative_to(folder).as_posix(): path.read_bytes() for path in folder.rglob("*")
            if path.is_file() and path.parent != folder}


# --------------------------------------------------------------------------- #
# The id, the manifest and its signature
# --------------------------------------------------------------------------- #


def test_ids_compare_as_numbers_and_only_real_days_are_ids():
    assert edition_id("2026.12.02.10") > edition_id("2026.12.02.9") > edition_id("2026.02.28.99")
    assert str(edition_id("2026.02.03.4")) == "2026.02.03.4"
    for text in ("2026.02.30.1", "2026.2.3.1", "2026.12.02", "2026.12.02.0", "2026.12.02.1\n", "٢٠٢٦.12.02.1", None, 5):
        with pytest.raises(ReleaseError):
            EditionId.parse(text)
    assert EditionId.of_tag("edition-2026.12.02.1") == edition_id(E2)
    assert [EditionId.of_tag(tag) for tag in ("v1.2.3", "2026.12.02.1", "edition-", "edition-edition-2026.12.02.1")] == [None] * 4


def test_the_release_key_and_its_spare_sign_editions_and_nobody_else_does(github):
    for key in (github.key, github.spare):
        assert verify(github.trust, edition_id(E1), *github.signed(E1, SMALL, signer=key)).edition == edition_id(E1)
    with pytest.raises(ReleaseError, match="trusted key"):
        verify(github.trust, edition_id(E1), *github.signed(E1, SMALL, signer=ed25519.Ed25519PrivateKey.generate()))


def test_a_signature_is_good_for_one_edition_and_one_manifest(github):
    payload, signature = github.signed(E1, SMALL)
    for edition, changed in ((E2, payload), (E1, payload.replace(b'"size": ', b'"size": 1')), (E1, payload + b"\n")):
        with pytest.raises(ReleaseError, match="trusted key"):
            verify(github.trust, edition_id(edition), changed, signature)


def test_no_signed_file_stands_in_for_another(github):
    """One key signs app releases, important marks and editions."""
    identity = Identity("roleband/roleband", github.trust.release_key, "RoleBand.Trial", "CN=Trial", github.trust.spare_key)
    payload, signature = github.signed(E1, SMALL)
    assert not is_important(identity, "1.2.3", signature)
    with pytest.raises(ReleaseError, match="does not match the trusted key"):
        verify_offer(identity, "0.0.1", b"", payload, signature)
    mark = sign_important(github.key, identity, "1.2.3")
    release = github.key.sign(b"checksum line\n" + payload)
    for other in (mark, release, github.key.sign(payload)):
        with pytest.raises(ReleaseError, match="trusted key"):
            verify(github.trust, edition_id(E1), payload, other)


@pytest.mark.parametrize(("fields", "says"), [
    ({"format": 2}, "format"),
    ({"edition": E2}, "another edition's"),
    ({"repository": "someone/else"}, "another repository's"),
    ({"commit": "main"}, "no data commit"),
    ({"expires": "2020-01-01T00:00:00Z"}, "before it was cut"),
    ({"expires": "2031-01-01T00:00:00"}, "no moment"),
    ({"schema": {"atlas": "4.0.0"}}, "schema version"),
    ({"withdraws": [E1]}, "earlier ones"),
    ({"withdraws": None}, "withdraws"),
    ({"reviewed": {"edition": E1, "reason": " "}}, "without a reason"),
    ({"reviewed": {"edition": E2, "reason": "new source"}}, "later edition"),
])
def test_a_signed_manifest_that_makes_no_sense_is_refused(github, fields, says):
    with pytest.raises(ReleaseError, match=says):
        verify(github.trust, edition_id(E1), *github.signed(E1, SMALL, **fields))


@pytest.mark.parametrize("name", [
    "../rungs.csv", "a/b.csv", "a\\b.csv", ".hidden", "rungs.csv.", "nul", "CON.csv", "a:b", "", "x" * 101, "RUNGS.csv"])
def test_a_file_name_a_disk_could_misread_is_refused(github, name):
    """Signed or not, a name never leaves the edition's folder nor meets another's file."""
    with pytest.raises(ReleaseError, match="cannot keep|twice"):
        verify(github.trust, edition_id(E1), *github.signed(E1, {**SMALL, f"atlas/{name}": b"x"}))


def test_what_a_later_version_adds_to_a_manifest_is_passed_over(github):
    record = github.manifest(E1, SMALL)
    datasets = {**record["datasets"], "places": {"files": {"cities.csv": {"sha256": "0" * 64, "size": 10**12}}}}
    found = verify(github.trust, edition_id(E1), *github.signed(
        E1, SMALL, datasets=datasets, schema={**SCHEMAS, "places": "9.0.0"}, mirrors=["elsewhere"]))
    assert {file.dataset for file in found.files} == {"atlas", "benefits"}


def test_data_keys_are_read_whole_or_not_at_all(github):
    keys = {"release_public_key": base64.b64encode(github.trust.release_key).decode(),
            "spare_release_public_key": base64.b64encode(github.trust.spare_key).decode()}
    record = {"format": 1, "repository": REPOSITORY, **keys}
    assert read_trust(record) == github.trust
    broken = [None, {}, {**record, "format": 2}, {**record, "extra": 1}, {**record, "repository": "no-owner"},
              {**record, "release_public_key": "AAAA"}, {**record, "release_public_key": "not base64!"},
              {**record, "spare_release_public_key": keys["release_public_key"]},
              {name: value for name, value in record.items() if name != "spare_release_public_key"}]
    for damaged in broken:
        with pytest.raises(ReleaseError):
            read_trust(damaged)


def test_the_cutting_tool_reads_a_manifest_with_only_the_signing_packages():
    blocked = "import sys; sys.modules.update(dict.fromkeys(('httpx', 'sqlalchemy', 'pydantic')))"
    found = subprocess.run([sys.executable, "-c", f"{blocked}; import tracker.dataset_editions.manifest"],
                           capture_output=True, text=True)
    assert found.returncode == 0, found.stderr


# --------------------------------------------------------------------------- #
# When a request is sent
# --------------------------------------------------------------------------- #


def test_without_data_keys_nothing_is_fetched_and_a_planted_edition_is_not_used(store, github):
    github.publish(E1, SMALL)
    assert ask(store, github, trust=None).status == "no-keys"
    assert ask(store, github, trust=None, manual=False).status == "no-keys"
    assert github.requests == [] and not store.root.exists()
    assert ask(store, github).status == "taken"
    assert start(store, github, trust=None) == SHIPPED_COPY
    assert store.running() is None
    assert start(store, github).edition == edition_id(E1), "the control: with keys it is used"


def test_with_update_checks_off_nothing_is_fetched_and_the_edition_in_use_stays(store, github):
    github.publish(E1, SMALL)
    ask(store, github)
    github.publish(E2, small("two"))
    github.requests.clear()
    for manual in (True, False):
        assert ask(store, github, allowed=False, manual=manual, now=NOW + 10 * AUTOMATIC_INTERVAL).status == "not-allowed"
    assert github.requests == []
    assert start(store, github).edition == edition_id(E1)


def test_it_checks_by_itself_once_a_day_and_whenever_asked(store, github):
    assert ask(store, github, manual=False).status == "up-to-date"
    assert ask(store, github, manual=False, now=NOW + AUTOMATIC_INTERVAL - 1).status == "throttled"
    assert len(github.requests) == 1
    assert ask(store, github, manual=True, now=NOW + 60).status == "up-to-date"
    assert ask(store, github, manual=False, now=NOW + 60 + AUTOMATIC_INTERVAL).status == "up-to-date"
    assert len(github.requests) == 3


def test_a_rate_limit_is_waited_out_even_when_asked(store, github):
    github.answer = lambda url: httpx.Response(429, headers={"Retry-After": "7200"})
    assert ask(store, github) == Result("rate-limited", until=NOW + 7200)
    github.answer = lambda url: None
    github.requests.clear()
    assert ask(store, github, now=NOW + 7199).status == "rate-limited"
    assert github.requests == []
    assert ask(store, github, now=NOW + 7201).status == "up-to-date"


def test_a_second_check_does_not_start_beside_a_running_one(store, github):
    github.publish(E1, SMALL)
    seen = []

    def meanwhile(_folder, _current):
        seen.append(ask(store, github).status)
        return examine.Report()

    assert ask(store, github, examine=meanwhile).status == "taken"
    assert seen == ["busy"]


# --------------------------------------------------------------------------- #
# What is taken
# --------------------------------------------------------------------------- #


def test_a_newer_edition_is_taken_and_the_next_start_reads_it(store, github):
    github.publish(E1, SMALL)
    assert ask(store, github) == Result("taken", edition_id(E1))
    assert store.running() is None, "a run already started keeps what it reads"
    used = start(store, github)
    assert used == InUse(edition_id(E1), store.folder(edition_id(E1)))
    assert contents(used.folder) == SMALL
    assert store.running() == edition_id(E1)
    github.requests.clear()
    assert ask(store, github).status == "up-to-date"
    assert len(github.requests) == 1, "only the listing: nothing is downloaded again"


def test_the_newest_is_taken_whatever_the_order_and_whatever_else_is_listed(store, github):
    github.publish("2026.12.02.9", small("nine"))
    github.publish("2026.12.02.10", small("ten"))
    github.publish(E1, SMALL)
    github.releases["v9.9.9"] = {"edition.json": b"", "edition.sig": b""}
    github.releases["edition-2027.01.01.1"] = {"edition.json": b"no signature is listed"}
    assert ask(store, github) == Result("taken", edition_id("2026.12.02.10"))


@pytest.mark.parametrize("fields", [{"draft": True}, {"prerelease": True}, {"html_url": "https://example.test/"}])
def test_a_release_that_is_not_out_is_not_an_edition(store, github, fields):
    github.publish(E1, SMALL)
    github.listing_fields = fields
    assert ask(store, github).status == "up-to-date"


def test_the_shipped_edition_is_not_downloaded_nor_an_older_one(store, github):
    github.publish(E1, SMALL)
    github.publish(E2, small("two"))
    assert ask(store, github, bundled=edition_id(E2)).status == "up-to-date"
    assert ask(store, github, bundled=edition_id(E1)) == Result("taken", edition_id(E2))


def test_a_stale_listing_never_brings_back_an_older_edition(store, github):
    for edition in (E1, E3):
        github.publish(edition, small(edition))
    ask(store, github, examine=lambda *_: examine.Report(problems=("unreadable",)))
    del github.releases[f"edition-{E3}"]
    assert ask(store, github).status == "up-to-date", "it has seen a newer one signed"
    assert start(store, github) == SHIPPED_COPY


def _cut_short(url: str) -> httpx.Response | None:
    return httpx.Response(200, content=b"company,code\n") if url.endswith("atlas.rungs.csv") else None


def _swapped(url: str) -> httpx.Response | None:
    same_size = SMALL["atlas/rungs.csv"].replace(b"L3", b"L9")
    return httpx.Response(200, content=same_size) if url.endswith("atlas.rungs.csv") and "assets" in url else None


def _elsewhere(url: str) -> httpx.Response | None:
    return httpx.Response(302, headers={"Location": "https://example.test/x"}) if url.endswith("atlas.rungs.csv") else None


@pytest.mark.parametrize("answer", [
    _cut_short, _swapped, _elsewhere,
    lambda url: httpx.Response(404) if url.endswith("atlas.rungs.csv") else None,
    lambda url: httpx.Response(200, content=b"\0" * 64) if url.endswith("edition.sig") else None,
    lambda url: httpx.Response(200, content=b"\0" * 65) if url.endswith("edition.sig") else None,
    lambda url: httpx.Response(200, content=b" " * (manifest.MANIFEST_LIMIT + 1)) if url.endswith("edition.json") else None,
    lambda url: httpx.Response(200, json={"message": "hello"}) if url.startswith("https://api.github.com/") else None,
    lambda url: httpx.Response(200, content=b"[" * 100_000) if url.startswith("https://api.github.com/") else None,
], ids=["cut short", "swapped", "elsewhere", "missing", "signature", "long signature", "huge manifest", "listing", "nested listing"])
def test_a_download_that_is_not_what_was_signed_changes_nothing_and_is_tried_again(store, github, answer):
    github.publish(E1, SMALL)
    ask(store, github)
    github.publish(E2, small("two"))
    github.answer = answer
    assert ask(store, github).status == "failed"
    assert start(store, github).edition == edition_id(E1)
    assert not (store.root / "staging").exists() and not store.folder(edition_id(E2)).exists()
    github.answer = lambda url: None
    assert ask(store, github) == Result("taken", edition_id(E2)), "the edition itself is not blamed"


def test_an_edition_signed_by_another_key_is_never_taken(store, github):
    github.publish(E1, SMALL, signer=ed25519.Ed25519PrivateKey.generate())
    assert ask(store, github).status == "failed"
    assert store.state().seen is None, "a stranger's id is not remembered as seen"
    assert start(store, github) == SHIPPED_COPY


def test_an_expired_edition_is_not_taken_but_one_in_use_stays(store, github):
    expires = datetime.fromtimestamp(NOW + 100, UTC).isoformat()
    github.publish(E1, SMALL, expires=expires)
    late = NOW + 100
    assert ask(store, github, now=late) == Result("refused", edition_id(E1), "it has expired")
    assert start(store, github) == SHIPPED_COPY
    assert ask(store, github, now=late - 1).status == "taken"
    assert ask(store, github, now=late + 1).status == "up-to-date"
    assert start(store, github).edition == edition_id(E1)


# --------------------------------------------------------------------------- #
# What this version cannot read, and what moved too far
# --------------------------------------------------------------------------- #


def test_another_major_schema_is_refused_before_its_files_are_fetched_until_the_code_changes(store, github):
    github.publish(E1, SMALL, schema={**SCHEMAS, "atlas": "5.0.0"})
    result = ask(store, github)
    assert (result.status, result.detail) == ("refused", "this version does not read atlas 5.0.0")
    assert not any("rungs.csv" in url for url in github.requests)
    github.requests.clear()
    assert ask(store, github).status == "up-to-date"
    assert len(github.requests) == 1, "this version does not ask for it again"
    assert ask(store, github, code="newer", schemas={**SCHEMAS, "atlas": "5.1.0"}).status == "taken"


def test_a_check_that_does_not_finish_blames_nobody(store, github):
    github.publish(E1, SMALL)

    def hangs(_folder, _current):
        raise NotExamined("no answer in 300 seconds")

    assert ask(store, github, examine=hangs) == Result("failed", detail="no answer in 300 seconds")
    assert store.state().refused == {}
    assert ask(store, github).status == "taken"


def large(_folder, _current):
    return examine.Report(over=("atlas/rungs.csv: 100 removed",))


def test_a_large_change_waits_for_a_yes_and_is_downloaded_once(store, github):
    github.publish(E1, SMALL)
    ask(store, github)
    github.publish(E2, small("two"))
    assert ask(store, github, examine=large) == Result("held", edition_id(E2), "atlas/rungs.csv: 100 removed")
    assert start(store, github).edition == edition_id(E1)
    github.requests.clear()
    assert ask(store, github, examine=large).status == "held"
    assert len(github.requests) == 1
    with pytest.raises(ReleaseError, match="not waiting"):
        say_yes(store, github, E3)
    say_yes(store, github, E2)
    assert start(store, github).edition == edition_id(E2)
    assert store.state().held is None and not store.held_folder(edition_id(E2)).exists()


def test_a_change_is_measured_against_the_edition_it_replaces_even_when_that_changes_meanwhile(store, github):
    """E2 waits, and gets its yes while E3 is being compared with E1. E3 is small beside E1 and large beside E2."""
    github.publish(E1, SMALL)
    ask(store, github)
    github.publish(E2, small("two"))
    ask(store, github, examine=large)
    github.publish(E3, small("three"))
    compared = []

    def examined(folder, current):
        compared.append(current.name)
        if len(compared) == 1:
            say_yes(store, github, E2)
            return examine.Report()
        return large(folder, current)

    assert ask(store, github, examine=examined).status == "held"
    assert compared == [E1, E2]
    assert start(store, github).edition == edition_id(E2)
    assert store.state().held.edition == edition_id(E3)


def test_a_waiting_edition_can_still_get_its_yes_when_a_newer_one_cannot_be_read(store, github):
    github.publish(E1, SMALL)
    ask(store, github, examine=large)
    github.publish(E2, small("two"), schema={**SCHEMAS, "atlas": "5.0.0"})
    assert ask(store, github).status == "refused"
    say_yes(store, github, E1)
    assert start(store, github).edition == edition_id(E1)


def test_an_edition_that_expired_while_it_waited_is_not_taken(store, github):
    github.publish(E1, SMALL, expires=datetime.fromtimestamp(NOW + 100, UTC).isoformat())
    ask(store, github, examine=large)
    with pytest.raises(ReleaseError, match="expired"):
        say_yes(store, github, E1, now=NOW + 100)
    assert start(store, github) == SHIPPED_COPY
    assert ask(store, github, now=NOW + 100).status == "refused", "and it no longer waits"


@pytest.mark.parametrize("damage", ["changed", "gone"])
def test_an_edition_damaged_while_it_waited_is_downloaded_again(store, github, damage):
    github.publish(E1, SMALL)
    ask(store, github, examine=large)
    folder = store.held_folder(edition_id(E1))
    if damage == "changed":
        _changed(folder)
    else:
        shutil.rmtree(folder)
    with pytest.raises(ReleaseError, match="no longer"):
        say_yes(store, github, E1)
    assert ask(store, github, examine=large).status == "held"
    say_yes(store, github, E1)
    assert contents(start(store, github).folder) == SMALL


def test_an_empty_file_is_a_file_of_an_edition(store, github):
    """A dataset may have no records yet."""
    files = {**SMALL, "benefits/observations.jsonl": b""}
    github.publish(E1, files)
    assert ask(store, github).status == "taken"
    assert contents(start(store, github).folder) == files


def test_a_newer_edition_replaces_the_one_that_waits(store, github):
    github.publish(E1, SMALL)
    ask(store, github, examine=large)
    github.publish(E2, small("two"))
    assert ask(store, github).status == "taken"
    assert store.state().held is None and not store.held_folder(edition_id(E1)).exists()


def test_a_large_change_accepted_when_it_was_cut_is_taken_also_by_an_install_that_skipped_it(store, github):
    """The accepted edition is E2. An install on E1 meets E3 first, whose own change was small."""
    accepted = {"edition": E2, "reason": "Levels reread from a new source"}
    github.publish(E1, SMALL)
    ask(store, github)
    github.publish(E3, small("three"), reviewed=accepted)
    assert ask(store, github, examine=large) == Result("taken", edition_id(E3))
    github.publish(E4, small("four"), reviewed=accepted)
    assert ask(store, github, examine=large).status == "held", "what was accepted is behind this install now"


# --------------------------------------------------------------------------- #
# Falling back
# --------------------------------------------------------------------------- #


def two_editions(store: Store, github: Publisher) -> None:
    for edition in (E1, E2):
        github.publish(edition, small(edition))
        assert ask(store, github).status == "taken"
        assert start(store, github).edition == edition_id(edition)


def test_a_withdrawn_edition_is_replaced_by_the_one_that_withdraws_it(store, github):
    two_editions(store, github)
    github.publish(E3, small(E1), withdraws=[E2])
    assert ask(store, github) == Result("taken", edition_id(E3))
    assert store.state().previous == edition_id(E1), "the way back skips the withdrawn one"
    assert start(store, github).edition == edition_id(E3)
    assert not store.folder(edition_id(E2)).exists()


def test_a_withdrawal_counts_even_when_its_own_edition_cannot_be_used(store, github):
    two_editions(store, github)
    github.publish(E3, small(E1), withdraws=[E2], schema={**SCHEMAS, "atlas": "5.0.0"})
    assert ask(store, github).status == "refused"
    assert start(store, github).edition == edition_id(E1)
    del github.releases[f"edition-{E3}"]
    assert ask(store, github, code="newer").status == "up-to-date", "a withdrawal is final for every version"


def test_a_long_history_of_withdrawals_is_not_kept_again_in_the_state(store, github):
    """Every manifest repeats it. Windows keeps no record above 128 KiB, and a check that cannot keep its state ends."""
    two_editions(store, github)
    withdraws = [E2, *(f"2026.01.{day:02}.{number}" for day in range(1, 11) for number in range(1, 501))]
    github.publish(E3, small("three"), withdraws=withdraws, schema={**SCHEMAS, "atlas": "5.0.0"})
    assert ask(store, github).status == "refused"
    assert (store.root / "state.json").stat().st_size < 4096
    assert start(store, github).edition == edition_id(E1), "the one in use is still known to be withdrawn"
    assert ask(store, github).status == "up-to-date"
    github.publish(E4, small("four"), withdraws=withdraws)
    assert ask(store, github) == Result("taken", edition_id(E4))
    assert contents(start(store, github).folder) == small("four")


def test_a_withdrawn_edition_that_waits_for_a_yes_can_no_longer_be_taken(store, github):
    github.publish(E1, SMALL)
    ask(store, github, examine=large)
    github.publish(E2, small("two"), withdraws=[E1], schema={**SCHEMAS, "atlas": "5.0.0"})
    ask(store, github)
    with pytest.raises(ReleaseError, match="not waiting"):
        say_yes(store, github, E1)


def _changed(folder: Path) -> None:
    path = folder / "atlas" / "rungs.csv"
    path.write_bytes(path.read_bytes().replace(b"L3", b"L9"))


def _planted(folder: Path) -> None:
    (folder / "benefits" / "extra.csv").write_bytes(b"x")


def _gone(folder: Path) -> None:
    (folder / "atlas" / "rungs.csv").unlink()


def _unsigned(folder: Path) -> None:
    path = folder / "edition.json"
    path.write_bytes(path.read_bytes().replace(b"\n}\n", b" \n}\n"))


@pytest.mark.parametrize("damage", [_changed, _planted, _gone, _unsigned])
def test_a_damaged_edition_falls_back_once_and_is_never_taken_again(store, github, damage):
    two_editions(store, github)
    damage(store.folder(edition_id(E2)))
    assert start(store, github).edition == edition_id(E1)
    assert store.running() == edition_id(E1)
    assert store.state().refused[edition_id(E2)].why == stores.DAMAGED
    assert ask(store, github).status == "up-to-date"
    assert start(store, github).edition == edition_id(E1), "the data does not flip back and forth"
    damage(store.folder(edition_id(E1)))
    assert start(store, github) == SHIPPED_COPY
    assert store.running() is None


def test_new_code_that_cannot_read_the_edition_goes_back_and_is_asked_once(store, github):
    two_editions(store, github)
    asked = []

    def cannot_read_two(folder: Path) -> tuple[str, ...]:
        asked.append(folder.name)
        return ("atlas/rungs.csv: gone",) if folder.name == E2 else ()

    assert start(store, github, contract=cannot_read_two).edition == edition_id(E2)
    assert asked == [], "this code read it before it was taken"
    for _ in range(2):
        assert start(store, github, code="newer", contract=cannot_read_two).edition == edition_id(E1)
    assert asked == [E2, E1]
    assert ask(store, github, code="newest").status == "taken", "a version that may read it takes it again"


def test_an_edition_that_could_not_be_examined_at_a_start_is_not_given_up(store, github):
    two_editions(store, github)

    def hangs(folder: Path) -> tuple[str, ...]:
        raise NotExamined("no answer")

    assert start(store, github, code="newer", contract=hangs) == SHIPPED_COPY, "nothing unread is used"
    assert start(store, github, code="newer").edition == edition_id(E2)


def test_the_way_back_is_kept_when_it_cannot_be_examined_now(store, github):
    """The edition in use is damaged, and new code has not read the one before it yet."""
    two_editions(store, github)
    _changed(store.folder(edition_id(E2)))

    def hangs(folder: Path) -> tuple[str, ...]:
        raise NotExamined("no answer")

    assert start(store, github, code="newer", contract=hangs) == SHIPPED_COPY
    assert start(store, github, code="newer").edition == edition_id(E1)


def test_an_edition_an_older_version_could_not_read_is_still_a_way_back(store, github):
    github.publish(E1, SMALL)
    ask(store, github)
    github.publish(E2, small("two"))
    ask(store, github, examine=lambda *_: examine.Report(problems=("a new column",)))
    assert ask(store, github, code="newer").status == "taken"
    github.publish(E3, small("three"))
    ask(store, github, code="newer")
    _changed(store.folder(edition_id(E3)))
    assert start(store, github, code="newer").edition == edition_id(E2)


def test_an_app_update_with_newer_data_wins_and_an_older_app_goes_on(store, github):
    two_editions(store, github)
    assert start(store, github, bundled=edition_id(E1)).edition == edition_id(E2)
    assert start(store, github, bundled=edition_id(E3)) == SHIPPED_COPY
    assert not store.folder(edition_id(E2)).exists()
    assert start(store, github, bundled=edition_id(E1)) == SHIPPED_COPY
    assert ask(store, github, bundled=edition_id(E1)) == Result("taken", edition_id(E2)), "it was never refused"


def test_only_what_can_still_be_used_is_kept(store, github):
    two_editions(store, github)
    github.publish(E3, small("three"))
    ask(store, github)
    kept = {path.name for path in (store.root / "editions").iterdir()}
    assert kept == {E2, E3}, "the one a running engine reads is also the way back"
    github.publish(E4, small("four"))
    ask(store, github)
    assert {path.name for path in (store.root / "editions").iterdir()} == {E2, E3, E4}, "E2 is still being read"
    start(store, github)
    assert {path.name for path in (store.root / "editions").iterdir()} == {E3, E4}


# --------------------------------------------------------------------------- #
# Stops and broken records
# --------------------------------------------------------------------------- #


class Stopped(BaseException):
    """The process ends here."""


def stop_at(monkeypatch, name: str, when: str) -> None:
    """End the process just before or just after the rename that puts `name` in its place."""
    if sys.platform == "win32":
        from tracker.platform import windows_fs

        places = [(windows_fs, "move"), (windows_fs, "_replace")]
    else:
        places = [(os, "replace"), (os, "rename")]
    for module, function in places:
        real = getattr(module, function)

        def rename(source, target, *args, real=real, **options):
            if Path(target).name != name:
                return real(source, target, *args, **options)
            if when == "after":
                real(source, target, *args, **options)
            raise Stopped

        monkeypatch.setattr(module, function, rename)


RENAMES = [(name, when) for name in ("checked.json", E2, "state.json") for when in ("before", "after")]


@pytest.mark.parametrize(("name", "when"), RENAMES)
def test_a_stop_while_taking_leaves_one_edition_whole_and_the_next_check_finishes(store, github, monkeypatch, name, when):
    github.publish(E1, SMALL)
    ask(store, github)
    github.publish(E2, small("two"))
    with monkeypatch.context() as stopped, pytest.raises(Stopped):

        def examined(_folder, _current):
            """The download is done; what follows takes it."""
            stop_at(stopped, name, when)
            return examine.Report()

        ask(store, github, examine=examined)
    written = (name, when) == ("state.json", "after")
    used = start(store, github)
    assert used.edition == edition_id(E2 if written else E1)
    assert contents(used.folder) == (small("two") if written else SMALL)
    assert ask(store, github).status == ("up-to-date" if written else "taken")
    assert contents(start(store, github).folder) == small("two")


@pytest.mark.parametrize(("name", "when"), [rename for rename in RENAMES if rename[0] != "checked.json"])
def test_a_stop_after_a_yes_loses_neither_the_yes_nor_the_download(store, github, monkeypatch, name, when):
    github.publish(E1, SMALL)
    ask(store, github)
    github.publish(E2, small("two"))
    ask(store, github, examine=large)
    with monkeypatch.context() as stopped, pytest.raises(Stopped):
        stop_at(stopped, name, when)
        say_yes(store, github, E2)
    github.requests.clear()
    if (name, when) != ("state.json", "after"):
        assert start(store, github).edition == edition_id(E1)
        assert ask(store, github, examine=large).status == "held"
        say_yes(store, github, E2)
    assert contents(start(store, github).folder) == small("two")
    assert not any("rungs.csv" in url for url in github.requests)


def test_a_newer_edition_that_comes_to_wait_during_a_second_yes_does_not_empty_the_first(store, github, monkeypatch):
    """The first yes stopped after it moved E2. During the second, another process holds E3 at the first
    moment the store is free, which clears what nothing names any more."""
    github.publish(E1, SMALL)
    ask(store, github)
    github.publish(E2, small("two"))
    ask(store, github, examine=large)
    with monkeypatch.context() as stopped, pytest.raises(Stopped):
        stop_at(stopped, E2, "after")
        say_yes(store, github, E2)
    github.publish(E3, small("three"))
    other, others, holds = Store(store.root), [], []
    locked = store.locked

    def store_is_free():
        if not others:
            others.append(ask(other, github, examine=large).status)

    @contextlib.contextmanager
    def watched():
        with locked():
            holds.append("held")
            yield
            holds.pop()
        store_is_free()

    def read(*args, **kwargs):
        manifest = read_edition(*args, **kwargs)
        if not holds:
            store_is_free()
        return manifest

    with monkeypatch.context() as watching:
        watching.setattr(store, "locked", watched)
        watching.setattr(stores, "read_edition", read)
        say_yes(store, github, E2)
    assert others == ["held"]
    used = start(store, github)
    assert (used.edition, contents(used.folder)) == (edition_id(E2), small("two"))
    assert store.state().held.edition == edition_id(E3)


def test_what_an_interrupted_download_left_is_cleared(store, github, monkeypatch):
    """A killed process clears nothing behind it."""
    github.publish(E1, SMALL)
    github.answer = lambda url: httpx.Response(404) if url.endswith("observations.jsonl") else None
    with monkeypatch.context() as killed:
        killed.setattr(stores, "_remove", lambda folder: None)
        assert ask(store, github).status == "failed"
    assert (store.root / "staging" / "atlas" / "rungs.csv").exists()
    github.answer = lambda url: None
    assert ask(store, github).status == "taken"
    assert contents(start(store, github).folder) == SMALL


@pytest.mark.parametrize("content", [b"", b"{", b"[]", b'{"format": 2, "active": "2026.12.02.1"}',
                                     b'{"format": 1, "active": "../../elsewhere"}',
                                     b'{"format": 1, "active": "2026.12.02.1", "refused": [1]}',
                                     b'{"format": 1, "active": "2026.12.02.1", "held": "2026.12.03.1"}',
                                     b'{"format": 1, "active": "2026.12.02.1", "held": {"over": 5}}',
                                     b'{"format": 1, "active": "2026.12.02.1", "refused": []}',
                                     b'{"format": 1, "active": "2026.12.02.1", "held": ""}',
                                     b'{"format": 1, "active": null, "checked_at": 1' + b"0" * 400 + b"}",
                                     b'{"format": 1, "active": ' + b"[" * 50_000 + b"]" * 50_000 + b"}"],
                         ids=["empty", "cut", "list", "newer format", "path", "refusals", "held", "over",
                              "empty refusals", "empty held", "number", "nesting"])
def test_a_state_record_it_cannot_read_means_the_shipped_copy(store, github, content):
    two_editions(store, github)
    (store.root / "state.json").write_bytes(content)
    assert start(store, github) == SHIPPED_COPY
    assert ask(store, github).status == "taken", "and the next check starts over"
    assert start(store, github).edition == edition_id(E2)


def _renamed(field: str) -> Callable[[bytes], bytes]:
    def change(content: bytes) -> bytes:
        record = json.loads(content)
        if field == "refused":
            record[field] = {"../../elsewhere": {"why": stores.DAMAGED}}
        elif field == "held":
            record[field]["edition"] = "../../elsewhere"
        else:
            record[field] = "../../elsewhere"
        return json.dumps(record).encode()

    return change


@pytest.mark.parametrize("change", [
    lambda record: record.replace(b'"format": 1', b'"format": 2'), lambda record: record[:-9],
    *(_renamed(field) for field in ("active", "previous", "seen", "held", "refused")),
], ids=["a newer version's", "damaged", "active", "previous", "seen", "held", "refused"])
def test_a_state_record_it_cannot_read_costs_no_edition(store, github, change):
    """Its editions are in use again, and the one that waits still waits, once the record can be read."""
    two_editions(store, github)
    github.publish(E3, small("three"))
    ask(store, github, examine=large)
    path = store.root / "state.json"
    kept = path.read_bytes()
    assert change(kept) != kept
    path.write_bytes(change(kept))
    assert start(store, github) == start(store, github) == SHIPPED_COPY
    path.write_bytes(kept)
    github.requests.clear()
    assert contents(start(store, github).folder) == small(E2)
    say_yes(store, github, E3)
    assert contents(start(store, github).folder) == small("three")
    assert github.requests == []


def test_a_record_removed_while_it_is_read_is_no_record(tmp_path, monkeypatch):
    path = tmp_path / "records" / "one.json"
    save(path, {"format": 1})
    assert load(path) == {"format": 1}
    found = Path.exists

    def exists(self, **options):
        there = found(self, **options)
        if self == path:
            self.unlink(missing_ok=True)
        return there

    monkeypatch.setattr(Path, "exists", exists)
    assert load(path) is None


@pytest.mark.skipif(sys.platform == "win32", reason="Windows folders carry no POSIX mode")
def test_the_store_is_this_accounts_only(store, github):
    github.publish(E1, SMALL)
    ask(store, github)
    assert store.root.stat().st_mode & 0o077 == 0


@pytest.mark.usefixtures("symlinks")
def test_a_link_in_place_of_a_file_is_damage(store, github, tmp_path):
    two_editions(store, github)
    path = store.folder(edition_id(E2)) / "atlas" / "rungs.csv"
    (tmp_path / "same.csv").write_bytes(path.read_bytes())
    path.unlink()
    os.symlink(tmp_path / "same.csv", path)
    assert start(store, github).edition == edition_id(E1)


# --------------------------------------------------------------------------- #
# With the real data and the real check
# --------------------------------------------------------------------------- #


def test_a_real_edition_is_read_by_a_process_of_its_own_and_taken(store, github):
    files = noted(shipped_files(), "read again")
    github.publish(E1, files)
    assert ask(store, github, examine=examine.against) == Result("taken", edition_id(E1))
    assert contents(start(store, github, code="newer", contract=examine.contract).folder) == files


def test_a_real_edition_that_lost_half_a_table_waits(store, github):
    github.publish(E1, without_rows(shipped_files(), "atlas/posted_pay.csv", 0.5))
    result = ask(store, github, examine=examine.against)
    assert result.status == "held" and result.detail.startswith("atlas/posted_pay.csv: ")
    assert "over the limit" in result.detail


def test_a_real_edition_this_version_cannot_read_is_refused_by_line(store, github):
    files = shipped_files()
    broken = files["atlas/rungs.csv"].replace(b"google,company,L3,entry", b"google,company,L3,galactic")
    github.publish(E1, {**files, "atlas/rungs.csv": broken})
    result = ask(store, github, examine=examine.against)
    assert result.status == "refused" and "atlas/rungs.csv:2 band: 'galactic'" in result.detail


def test_the_comparison_is_with_the_edition_in_use_not_the_shipped_copy(store, github):
    half = without_rows(shipped_files(), "atlas/posted_pay.csv", 0.5)
    github.publish(E1, half)
    ask(store, github)  # taken without the limit, as a person may
    github.publish(E2, noted(half, "read again"))
    assert ask(store, github, examine=examine.against) == Result("taken", edition_id(E2))


def test_the_examiner_answers_for_the_app_whatever_data_the_caller_reads(tmp_path, github, monkeypatch):
    monkeypatch.setenv("ROLEBAND_DATASET_DIR", str(tmp_path / "nowhere"))
    folder = github.write(tmp_path / "edition", E1, shipped_files())
    assert examine.against(folder, None) == examine.Report()


def test_a_store_named_from_the_working_folder_is_examined_there(tmp_path, github, monkeypatch):
    """The examiner runs in another folder."""
    github.write(tmp_path / "edition", E1, SMALL)
    monkeypatch.chdir(tmp_path)
    asked = []
    monkeypatch.setattr(subprocess, "run", lambda command, **_: asked.append(command) or subprocess.CompletedProcess(
        command, 0, '{"problems": [], "over": []}\n', ""))
    examine.against(Path("edition"), Path("edition"))
    assert asked[0][3:] == [str(tmp_path / "edition"), "--against", str(tmp_path / "edition")]


def test_an_examiner_that_dies_is_not_an_answer(tmp_path, monkeypatch):
    monkeypatch.setattr(examine, "SECONDS", 0.01)
    with pytest.raises(NotExamined, match="no answer"):
        examine.contract(tmp_path)
    monkeypatch.undo()
    monkeypatch.setattr(sys, "executable", sys.executable)
    monkeypatch.setattr(examine, "__name__", "tracker.no_such_module")
    with pytest.raises(NotExamined, match="no_such_module"):
        examine.contract(tmp_path)


def test_the_state_survives_being_written_and_read(store, github):
    """Every field, or a restart would forget a refusal or a wait."""
    two_editions(store, github)
    kept = State(
        active=edition_id(E2), previous=edition_id(E1), seen=edition_id(E4), attempted_at=NOW + 2, checked_at=NOW + 1,
        rate_limited_until=NOW + 3, held=Held(edition_id(E4), ("atlas/rungs.csv: 9 removed",)),
        refused={edition_id(E4): Refusal(stores.WITHDRAWN, "by edition 2026.12.05.1"),
                 edition_id(E2): Refusal(stores.CONTRACT, "a column is gone", CODE)})
    assert all(getattr(kept, field.name) for field in fields(State)), "a new field joins this test"
    store.change(lambda state: kept)
    assert Store(store.root).state() == kept
