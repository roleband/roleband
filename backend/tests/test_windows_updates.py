"""The Windows app asks for updates only as allowed and offers only verified, newer releases."""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
from pathlib import Path

import httpx
import psutil
import pytest
from cryptography.hazmat.primitives.asymmetric import ed25519

from tracker.platform import release_feed, windows_updates
from tracker.platform.windows_release import (
    Identity,
    ReleaseError,
    mark_name,
    names,
    prepare,
    sign_important,
)
from tracker.platform.windows_updates import AUTOMATIC_INTERVAL, check, record_consent

FEED = "roleband/roleband-trials"
NOW = 1_800_000_000.0


def release(version: str, *, assets: list[str] | None = None, tag: str | None = None, **fields) -> dict:
    """One entry of GitHub's release list: a published stable release of the feed, unless `fields` say otherwise."""
    tag = tag or f"v{version}"
    return {"tag_name": tag, "draft": False, "prerelease": False,
            "html_url": f"https://github.com/{FEED}/releases/tag/{tag}",
            "assets": [{"name": name} for name in (names(version) if assets is None else assets)], **fields}


class Feed:
    """A fake GitHub: the API's list of recent releases, asset downloads through a CDN redirect, and a request log."""

    def __init__(self, tmp_path, key, identity):
        self.tmp_path, self.key, self.identity = tmp_path, key, identity
        self.releases: dict[str, dict[str, bytes]] = {}
        self.latest: str | None = None
        self.requests: list[str] = []
        self.listing_override: httpx.Response | None = None
        self.redirect_to = "https://release-assets.githubusercontent.com/assets/{name}"
        self.redirects = 1

    def publish(self, version, *, tamper=False):
        package = self.tmp_path / f"{version}.msix"
        package.write_bytes(f"package {version}".encode() * 32)
        files = prepare(package, self.tmp_path / f"release-{version}", self.identity, self.key,
                        version=version, revision=0, commit="b" * 40)
        content = {path.name: path.read_bytes() for path in files}
        if tamper:
            metadata = names(version)[2]
            content[metadata] = content[metadata].replace(b'"bytes": ', b'"bytes": 1')
        self.releases[version] = content
        self.latest = version

    def mark(self, version, *, key=None, signed_for=None, content=None):
        """Attach the release's important mark, signed by `key` for `signed_for`, or the given bytes."""
        if content is None:
            signer = key or self.key
            content = signer.sign(f"roleband-important v{signed_for or version}\n".encode())
        self.releases[version][mark_name(version)] = content

    def listing(self) -> list[dict]:
        """The releases as GitHub lists them: newest first, each with the names of its files."""
        return [release(version, assets=list(content)) for version, content in reversed(self.releases.items())]

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(str(request.url))
        assert "Authorization" not in request.headers and "Cookie" not in request.headers
        url = str(request.url)
        if url == f"https://api.github.com/repos/{FEED}/releases?per_page=20":
            if self.listing_override is not None:
                return self.listing_override
            return httpx.Response(200, json=self.listing())
        prefix = f"https://github.com/{FEED}/releases/download/v"
        if url.startswith(prefix) and "/hop" in url:
            hops = int(url.rsplit("/hop", 1)[1].split("/")[0])
            return self._redirect(url.rsplit("/", 1)[1], hops)
        if url.startswith(prefix):
            version, _, name = url.removeprefix(prefix).partition("/")
            if name not in self.releases.get(version, {}):
                return httpx.Response(404)
            return self._redirect(name, self.redirects)
        if url.startswith("https://release-assets.githubusercontent.com/assets/"):
            name = url.rsplit("/", 1)[1]
            for content in self.releases.values():
                if name in content:
                    return httpx.Response(200, content=content[name])
            return httpx.Response(404)
        return httpx.Response(404)

    def _redirect(self, name, remaining):
        if remaining > 1:
            target = f"https://github.com/{FEED}/releases/download/v{self.latest}/hop{remaining - 1}/{name}"
        else:
            target = self.redirect_to.format(name=name)
        return httpx.Response(302, headers={"Location": target})

    @property
    def transport(self):
        return httpx.MockTransport(self.handler)


@pytest.fixture
def key():
    return ed25519.Ed25519PrivateKey.generate()


@pytest.fixture
def identity(key):
    return Identity(FEED, key.public_key().public_bytes_raw(), "RoleBand.Windows.Trial", "CN=RoleBand Windows Trial")


@pytest.fixture
def feed(tmp_path, key, identity):
    return Feed(tmp_path, key, identity)


@pytest.fixture
def state(tmp_path):
    return tmp_path / "state"


def run(state, identity, feed, *, manual, now=NOW, installed="0.1.2"):
    return check(state, identity, installed, manual=manual, now=now, transport=feed.transport)


def allow(state, automatic):
    record_consent(state, automatic=automatic, text="Check for RoleBand updates once a day.", language="en", now=NOW)


def test_an_install_that_never_chose_checks_once_a_day_without_recording_a_choice(state, identity, feed):
    feed.publish("0.1.3")
    assert windows_updates.status(state, identity, "0.1.2")["automatic"] is True
    assert run(state, identity, feed, manual=False).status == "offered"
    assert feed.requests[0].startswith("https://api.github.com/")
    assert not (state / windows_updates.CONSENT).exists(), "a choice the person never made is not recorded"
    assert run(state, identity, feed, manual=False, now=NOW + 1).status == "throttled"


def test_a_choice_to_turn_checks_on_after_turning_them_off_checks_again(state, identity, feed):
    feed.publish("0.1.3")
    allow(state, False)
    assert windows_updates.status(state, identity, "0.1.2")["automatic"] is False
    allow(state, True)
    assert run(state, identity, feed, manual=False).status == "offered"


def test_declined_automatic_checks_still_allow_one_manual_request(state, identity, feed):
    feed.publish("0.1.3")
    allow(state, False)
    assert run(state, identity, feed, manual=False).status == "not-allowed"
    assert feed.requests == []
    assert run(state, identity, feed, manual=True).status == "offered"
    assert feed.requests[0].startswith("https://api.github.com/")
    assert json.loads((state / windows_updates.CONSENT).read_text())["automatic"] is False


def test_automatic_checks_run_once_a_day_even_after_a_failure(state, identity, feed):
    feed.listing_override = httpx.Response(500)
    allow(state, True)
    assert run(state, identity, feed, manual=False).status == "failed"
    assert len(feed.requests) == 1
    assert run(state, identity, feed, manual=False, now=NOW + AUTOMATIC_INTERVAL - 1).status == "throttled"
    assert len(feed.requests) == 1
    feed.listing_override = None
    feed.publish("0.1.3")
    assert run(state, identity, feed, manual=False, now=NOW + AUTOMATIC_INTERVAL).status == "offered"


def test_a_release_with_only_the_mac_files_is_no_update_yet_and_offered_once_windows_files_arrive(state, identity, feed):
    feed.publish("0.1.3")
    windows = feed.releases["0.1.3"]
    feed.releases["0.1.3"] = {"RoleBand-0.1.3.dmg": b"the macOS image"}
    waiting = run(state, identity, feed, manual=True)
    assert (waiting.status, waiting.offer) == ("up-to-date", None), "never 'couldn't check', never an offer"
    assert windows_updates.status(state, identity, "0.1.2")["checked_at"] == NOW
    feed.releases["0.1.3"] = {**feed.releases["0.1.3"], **windows}
    arrived = run(state, identity, feed, manual=True, now=NOW + 1)
    assert (arrived.status, arrived.offer.version) == ("offered", "0.1.3")


def test_a_newest_release_with_only_the_mac_files_does_not_hide_an_older_one_with_windows_files(state, identity, feed):
    """The feed's releases are shared with the macOS app: the newest may carry only its files while one before it,
    still newer than the installed version, carries this app's."""
    feed.publish("0.1.3")
    feed.releases["0.1.4"] = {"RoleBand-0.1.4.dmg": b"the macOS image"}
    result = run(state, identity, feed, manual=True)
    assert (result.status, result.offer.version) == ("offered", "0.1.3")
    assert not any("v0.1.4" in url for url in feed.requests), "a release without this app's files is not asked for them"


def test_the_newest_release_with_windows_files_is_the_one_offered(state, identity, feed):
    for version in ("0.1.3", "0.1.5", "0.1.4"):
        feed.publish(version)
    result = run(state, identity, feed, manual=True)
    assert (result.status, result.offer.version) == ("offered", "0.1.5"), "by version, not by place in the list"


def test_a_kept_offer_stands_while_the_feed_has_nothing_newer(state, identity, feed):
    feed.publish("0.1.3")
    assert run(state, identity, feed, manual=True).offer.version == "0.1.3"
    feed.releases["0.1.4"] = {"RoleBand-0.1.4.dmg": b"the macOS image"}
    later = run(state, identity, feed, manual=True, now=NOW + 1)
    assert (later.status, later.offer.version) == ("offered", "0.1.3"), "never 'up to date' beside an offer"


def test_a_verified_offer_survives_a_restart_and_a_later_failure(state, identity, feed):
    feed.publish("0.1.3")
    first = run(state, identity, feed, manual=True)
    assert (first.status, first.offer.version) == ("offered", "0.1.3")
    feed.listing_override = httpx.Response(500)
    later = run(state, identity, feed, manual=True, now=NOW + 1)
    assert (later.status, later.offer) == ("failed", first.offer)


def test_an_older_listing_never_replaces_a_verified_offer(state, identity, feed):
    feed.publish("0.1.4")
    assert run(state, identity, feed, manual=True).offer.version == "0.1.4"
    feed.latest = "0.1.3"
    feed.releases.pop("0.1.4")
    feed.publish("0.1.3")
    asked = len(feed.requests)
    result = run(state, identity, feed, manual=True, now=NOW + 1)
    assert (result.status, result.offer.version) == ("offered", "0.1.4")
    assert len(feed.requests) == asked + 1, "only the listing was read"


def _important(state, identity):
    return windows_updates.status(state, identity, "0.1.2")["important"]


def test_an_important_mark_the_release_key_signed_for_its_release_marks_the_offer(state, identity, feed, key):
    feed.publish("0.1.3")
    feed.mark("0.1.3")
    assert run(state, identity, feed, manual=True).offer.version == "0.1.3"
    assert _important(state, identity), "the signed mark is kept with the offer"
    assert sign_important(key, identity, "0.1.3") == feed.releases["0.1.3"][mark_name("0.1.3")]
    with pytest.raises(ReleaseError):
        sign_important(ed25519.Ed25519PrivateKey.generate(), identity, "0.1.3")


def test_a_release_without_a_listed_mark_is_not_asked_for_one(state, identity, feed):
    feed.publish("0.1.3")
    run(state, identity, feed, manual=True)
    assert not _important(state, identity)
    assert not any(url.endswith(".important") for url in feed.requests)


@pytest.mark.parametrize("mark", [
    pytest.param({"key": ed25519.Ed25519PrivateKey.generate()}, id="another key"),
    pytest.param({"signed_for": "0.1.2"}, id="another version's mark"),
    pytest.param({"content": b"\0" * 63}, id="too short"),
    pytest.param({"content": b"\0" * 65}, id="too long"),
])
def test_a_mark_that_is_not_the_release_key_s_signature_on_this_version_is_no_mark(state, identity, feed, mark):
    feed.publish("0.1.3")
    feed.mark("0.1.3", **mark)
    result = run(state, identity, feed, manual=True)
    assert (result.status, result.offer.version) == ("offered", "0.1.3"), "a bad mark never stops the offer"
    assert not _important(state, identity)


def test_a_mark_attached_after_the_release_is_read_by_the_next_check_and_then_stays(state, identity, feed):
    feed.publish("0.1.3")
    run(state, identity, feed, manual=True)
    assert not _important(state, identity)
    feed.mark("0.1.3")
    run(state, identity, feed, manual=True, now=NOW + 1)
    assert _important(state, identity), "a mark can be added once the release has shipped"
    del feed.releases["0.1.3"][mark_name("0.1.3")]
    asked = len(feed.requests)
    run(state, identity, feed, manual=True, now=NOW + 2)
    assert _important(state, identity), "a mark once read cannot be withdrawn"
    assert len(feed.requests) == asked + 1, "a mark already read is not read again"


def test_a_newer_release_starts_unmarked_and_a_kept_mark_must_still_verify(state, identity, feed, key):
    feed.publish("0.1.3")
    feed.mark("0.1.3")
    run(state, identity, feed, manual=True)
    record = json.loads((state / windows_updates.CHECK).read_text())
    record["offer"]["important"] = base64.b64encode(key.sign(b"roleband-important v0.1.4\n")).decode()
    (state / windows_updates.CHECK).write_text(json.dumps(record))
    assert not _important(state, identity), "a kept mark counts only for its own version"
    feed.publish("0.1.4")
    run(state, identity, feed, manual=True, now=NOW + 1)
    assert windows_updates.status(state, identity, "0.1.2")["offer"] == "0.1.4"
    assert not _important(state, identity), "a newer release carries its own mark or none"


def test_installing_the_offered_version_retires_the_offer(state, identity, feed):
    feed.publish("0.1.3")
    run(state, identity, feed, manual=True)
    result = run(state, identity, feed, manual=True, now=NOW + 1, installed="0.1.3")
    assert (result.status, result.offer) == ("up-to-date", None)
    assert "offer" not in json.loads((state / windows_updates.CHECK).read_text())


def test_tampered_metadata_offers_nothing(state, identity, feed):
    feed.publish("0.1.3", tamper=True)
    assert run(state, identity, feed, manual=True) == windows_updates.Result("failed", None)


def test_a_release_whose_files_are_not_all_published_offers_nothing(state, identity, feed):
    feed.publish("0.1.3")
    del feed.releases["0.1.3"][names("0.1.3")[3]]
    assert run(state, identity, feed, manual=True).status == "failed"


@pytest.mark.parametrize("target", [
    "https://evil.example/assets/{name}", "http://release-assets.githubusercontent.com/assets/{name}",
    "https://release-assets.githubusercontent.com:8443/assets/{name}",
    "https://user:pw@release-assets.githubusercontent.com/assets/{name}",
    "https://github.com/someone/else/releases/download/v0.1.3/{name}",
])
def test_release_files_are_read_only_from_the_feed_and_its_cdn(state, identity, feed, target):
    feed.publish("0.1.3")
    feed.redirect_to = target
    assert run(state, identity, feed, manual=True).status == "failed"
    assert not any("evil" in url or "someone" in url or ":8443" in url for url in feed.requests[1:])


@pytest.mark.parametrize("redirects, status", [(5, "offered"), (6, "failed")])
def test_a_chain_of_redirects_is_bounded(state, identity, feed, redirects, status):
    feed.publish("0.1.3")
    feed.redirects = redirects
    assert run(state, identity, feed, manual=True).status == status


def test_a_rate_limit_delays_manual_checks_until_it_ends(state, identity, feed):
    feed.listing_override = httpx.Response(429, headers={"Retry-After": "120"})
    result = run(state, identity, feed, manual=True)
    assert (result.status, result.until) == ("rate-limited", NOW + 120)
    asked = len(feed.requests)
    assert run(state, identity, feed, manual=True, now=NOW + 119).status == "rate-limited"
    assert len(feed.requests) == asked
    feed.listing_override = None
    feed.publish("0.1.3")
    assert run(state, identity, feed, manual=True, now=NOW + 120).status == "offered"


def test_an_exhausted_api_quota_waits_for_its_reset(state, identity, feed):
    reset = int(NOW) + 3600
    feed.listing_override = httpx.Response(403, headers={"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(reset)})
    assert run(state, identity, feed, manual=True).until == reset


@pytest.mark.parametrize("listing", [
    httpx.Response(301, headers={"Location": "https://evil.example/releases"}),
    httpx.Response(200, content=b"[" * (release_feed.LISTING_LIMIT + 1)),
    httpx.Response(200, content=b"not json"),
    httpx.Response(200, json=release("0.1.3")),
])
def test_a_listing_that_is_not_the_feed_s_list_of_releases_fails_the_check(state, identity, feed, listing):
    feed.publish("0.1.3")
    feed.listing_override = listing
    assert run(state, identity, feed, manual=True).status == "failed"
    assert len(feed.requests) == 1, "no release file is read for a refused listing"


@pytest.mark.parametrize("entry", [
    release("0.1.4", draft=True),
    release("0.1.4", prerelease=True),
    release("0.1.4", html_url="https://github.com/someone/else/releases/tag/v0.1.4"),
    release("0.1.4", tag="v0.1.4-rc.1"),
    release("0.1.4", assets=None) | {"assets": "RoleBand-0.1.4-Windows-x64.sha256"},
    "v0.1.4",
])
def test_an_entry_that_is_not_a_published_stable_release_of_the_feed_is_passed_over(state, identity, feed, entry):
    feed.publish("0.1.3")
    feed.publish("0.1.4")
    feed.listing_override = httpx.Response(200, json=[entry, release("0.1.3")])
    result = run(state, identity, feed, manual=True)
    assert (result.status, result.offer.version) == ("offered", "0.1.3")
    assert not any("v0.1.4" in url for url in feed.requests), "no file of a passed-over release is read"


def test_a_consent_choice_needs_its_words(state):
    with pytest.raises(ValueError):
        record_consent(state, automatic=True, text=" ", language="en")
    with pytest.raises(ValueError):
        record_consent(state, automatic="yes", text="Check daily.", language="en")


windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows update requires Windows")


def _desktop(state, *arguments):
    return subprocess.run([psutil.Process().exe(), "-I", "-B", str(Path(__file__).resolve().parents[1] / "desktop.py"),
                           "--source", "update", *arguments, "--state", str(state)],
                          env={**os.environ, "__PYVENV_LAUNCHER__": sys.executable},
                          capture_output=True, text=True, encoding="utf-8", timeout=120)


@windows_only
def test_the_desktop_command_records_the_choice_with_its_words(tmp_path):
    from tracker.platform.windows_private import private_directory

    state = tmp_path / "state"
    private_directory(state)
    result = _desktop(state, "consent", "--automatic", "on", "--text", "Buscar actualizaciones una vez al día.",
                      "--language", "es")
    assert result.returncode == 0, result.stderr
    record = json.loads((state / windows_updates.CONSENT).read_text(encoding="utf-8"))
    assert (record["automatic"], record["text"], record["language"]) == (
        True, "Buscar actualizaciones una vez al día.", "es")


@windows_only
def test_a_build_without_an_update_identity_never_asks_the_feed(tmp_path):
    from tracker.platform.windows_private import private_directory

    state = tmp_path / "state"
    private_directory(state)
    result = _desktop(state, "check", "--manual")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["status"] == "unavailable"
    assert not (state / windows_updates.CHECK).exists(), "no attempt was recorded, so no request was made"


def test_only_a_check_the_feed_answered_counts_as_checked(state, identity, feed):
    feed.listing_override = httpx.Response(500)
    run(state, identity, feed, manual=True)
    assert windows_updates.status(state, identity, "0.1.2")["checked_at"] is None, "a failed check is not a check"
    feed.listing_override = None
    feed.publish("0.1.2")
    assert run(state, identity, feed, manual=True, now=NOW + 1).status == "up-to-date"
    assert windows_updates.status(state, identity, "0.1.2")["checked_at"] == NOW + 1
    feed.listing_override = httpx.Response(500)
    run(state, identity, feed, manual=True, now=NOW + 2)
    assert windows_updates.status(state, identity, "0.1.2")["checked_at"] == NOW + 1, "the last success stays"
    feed.listing_override = None
    feed.publish("0.1.3")
    assert run(state, identity, feed, manual=True, now=NOW + 3).status == "offered"
    assert run(state, identity, feed, manual=True, now=NOW + 4).status == "offered"
    assert windows_updates.status(state, identity, "0.1.2")["checked_at"] == NOW + 4


def test_a_version_just_installed_checks_once_whatever_the_one_before_did(state, identity, feed):
    allow(state, True)
    feed.publish("0.1.3")
    assert run(state, identity, feed, manual=False, installed="0.1.2").status == "offered"
    assert run(state, identity, feed, manual=False, now=NOW + 60, installed="0.1.2").status == "throttled"
    assert run(state, identity, feed, manual=False, now=NOW + 60, installed="0.1.3").status == "up-to-date", \
        "the updated version asks for itself"
    assert run(state, identity, feed, manual=False, now=NOW + 120, installed="0.1.3").status == "throttled"


def test_a_check_counts_only_for_the_version_that_made_it(state, identity, feed):
    feed.publish("0.1.3")
    run(state, identity, feed, manual=True, installed="0.1.3")
    assert windows_updates.status(state, identity, "0.1.3")["checked_at"] == NOW
    assert windows_updates.status(state, identity, "0.1.2")["checked_at"] is None, \
        "after an Undo, the newer version's 'up to date' says nothing about this one"


def test_a_version_this_installation_undid_is_not_offered_again(state, identity, feed):
    feed.publish("0.1.3")
    assert run(state, identity, feed, manual=True).offer.version == "0.1.3"
    assert windows_updates.status(state, identity, "0.1.2", held_back="0.1.3")["offer"] is None, "the kept offer is dropped"
    assert windows_updates.stored_offer(state, identity, "0.1.2", held_back="0.1.3") is None, "nothing to download"
    held = check(state, identity, "0.1.2", manual=True, now=NOW + 1, transport=feed.transport, held_back="0.1.3")
    assert (held.status, held.offer) == ("up-to-date", None)
    feed.publish("0.1.4")
    newer = check(state, identity, "0.1.2", manual=True, now=NOW + 2, transport=feed.transport, held_back="0.1.3")
    assert (newer.status, newer.offer.version) == ("offered", "0.1.4"), "a newer release is offered"


def test_status_reads_what_checks_kept_without_asking_the_feed(state, identity, feed):
    assert windows_updates.status(state, identity, "0.1.2") == {
        "automatic": True, "checked_at": None, "offer": None, "release_page": None, "important": False,
        "rate_limited_until": None}
    allow(state, False)
    feed.publish("0.1.3")
    run(state, identity, feed, manual=True)
    asked = len(feed.requests)
    kept = windows_updates.status(state, identity, "0.1.2")
    assert (kept["automatic"], kept["offer"], kept["checked_at"]) == (False, "0.1.3", NOW)
    assert kept["release_page"] == f"https://github.com/{FEED}/releases/tag/v0.1.3", "the offer's notes are on its page"
    assert windows_updates.status(state, identity, "0.1.3")["offer"] is None, "an installed offer is no offer"
    feed.listing_override = httpx.Response(429, headers={"Retry-After": "120"})
    run(state, identity, feed, manual=True, now=NOW + 1)
    assert windows_updates.status(state, identity, "0.1.2")["rate_limited_until"] == NOW + 121
    assert len(feed.requests) == asked + 1, "only the rate-limited check asked"


@windows_only
def test_a_source_run_never_takes_the_committed_identity(tmp_path, monkeypatch, capsys):
    """The checkout commits RoleBand's release identity for release builds. A source run of the engine reports
    updates unavailable instead of reading the real feed with it; only a package's own copy is trusted."""
    from scripts import windows_update
    from tracker.platform import paths

    assert (paths.REPO_ROOT / "launcher" / "windows" / "release-identity.json").is_file()
    monkeypatch.setattr(paths, "PACKAGED", False)
    assert windows_update.main(["status", "--state", str(tmp_path / "state")]) == 0
    assert json.loads(capsys.readouterr().out) == {"status": "unavailable", "reason": "This build carries no update identity."}


@windows_only
@pytest.mark.parametrize("identity", ["missing", "damaged"])
def test_a_build_without_a_usable_identity_still_names_the_update_it_left_applying(tmp_path, monkeypatch, capsys, identity):
    """The native host asks Windows whether it is still installing an update this version began before `resume`
    settles it as never having happened, and it learns of that update only from `status`."""
    from scripts import windows_update
    from tracker.platform import releases
    from tracker.platform import windows_update_journal as journal
    from tracker.platform.windows_private import private_directory

    state = tmp_path / "state"
    private_directory(state)
    damaged = tmp_path / "release-identity.json"
    damaged.write_text("{", encoding="utf-8")
    monkeypatch.setattr(windows_update, "identity_path", lambda: None if identity == "missing" else damaged)
    monkeypatch.setattr(releases, "running_version", lambda *_: "0.1.2")
    windows_update.main(["status", "--state", str(state)])
    assert "update" not in json.loads(capsys.readouterr().out), "no update, nothing named"
    journal.begin(state, from_version="0.1.2", to_version="0.1.3", package=tmp_path / "update.msix", package_sha256="a" * 64)
    windows_update.main(["status", "--state", str(state)])
    answer = json.loads(capsys.readouterr().out)
    assert answer["status"] == "unavailable"
    assert {key: answer["update"][key] for key in ("phase", "from", "to", "running", "package")} == {
        "phase": "applying", "from": "0.1.2", "to": "0.1.3", "running": "from", "package": "update.msix"}
    windows_update.main(["check", "--state", str(state)])
    assert "update" not in json.loads(capsys.readouterr().out), "only status names it"


def test_only_a_package_names_an_update_identity(monkeypatch):
    """The path itself, on every platform: a package's resources hold its identity, a source checkout names none."""
    from scripts import windows_update
    from tracker.platform import paths

    monkeypatch.setattr(paths, "PACKAGED", False)
    assert windows_update.identity_path() is None
    monkeypatch.setattr(paths, "PACKAGED", True)
    assert windows_update.identity_path() == paths.REPO_ROOT / "release-identity.json"


def test_a_store_build_names_no_update_identity_even_when_its_resources_hold_one(monkeypatch):
    from scripts import windows_update
    from tracker.platform import paths

    monkeypatch.setattr(paths, "PACKAGED", True)
    monkeypatch.setattr(paths, "STORE", True)
    assert windows_update.identity_path() is None
    assert windows_update.store_build()
    monkeypatch.setattr(paths, "STORE", False)
    assert windows_update.identity_path() == paths.REPO_ROOT / "release-identity.json"
    assert not windows_update.store_build()


@windows_only
@pytest.mark.parametrize("action", [["status"], ["check"], ["check", "--manual"], ["download"],
                                    ["begin", "--package", "update.msix"], ["recover-begin"]])
def test_a_store_build_never_asks_the_release_feed(tmp_path, monkeypatch, capsys, action):
    """The Store updates its copy: every update action answers that, even with a usable identity and a stored offer
    beside it, and none opens a connection or touches the journal."""
    from scripts import windows_update
    from tracker.platform import paths, releases, windows_packages
    from tracker.platform import windows_update_journal as journal
    from tracker.platform.windows_private import private_directory

    state = tmp_path / "state"
    private_directory(state)
    usable = tmp_path / "release-identity.json"
    usable.write_text(json.dumps({"format": 1, "feed": "roleband/roleband", "release_public_key": base64.b64encode(
        bytes(32)).decode(), "package_name": "RoleBand.RoleBand", "publisher": "CN=RoleBand"}), encoding="utf-8")
    monkeypatch.setattr(windows_update, "identity_path", lambda: usable)
    monkeypatch.setattr(paths, "PACKAGED", True)
    monkeypatch.setattr(paths, "STORE", True)
    monkeypatch.setattr(releases, "running_version", lambda *_: "0.1.2")

    def refuse(*_args, **_kwargs):
        raise AssertionError("a Store build contacted the release feed")

    monkeypatch.setattr(httpx.Client, "__init__", refuse)
    for module, name in ((windows_updates, "check"), (windows_updates, "fetch_release"),
                         (windows_packages, "download"), (windows_packages, "retain_running")):
        monkeypatch.setattr(module, name, refuse)
    assert windows_update.main([action[0], "--state", str(state), *action[1:]]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "status": "unavailable", "reason": "The Microsoft Store updates this build.", "store": True}
    assert journal.read(state) is None, "nothing journaled"
    # Negative control: the same build marked as GitHub's release reads its identity and asks the feed.
    monkeypatch.setattr(paths, "STORE", False)
    if action == ["check"]:
        with pytest.raises(AssertionError, match="contacted the release feed"):
            windows_update.main([action[0], "--state", str(state), *action[1:]])


def _download_command(state, identity, feed, monkeypatch):
    import base64

    from scripts import windows_update
    from tracker.platform import releases
    from tracker.platform.windows_private import private_directory

    private_directory(state)
    feed.publish("0.1.3")
    run(state, identity, feed, manual=True)
    stamped = state.parent / "release-identity.json"
    stamped.write_text(json.dumps({"format": 1, "feed": identity.feed,
                                   "release_public_key": base64.b64encode(identity.release_key).decode(),
                                   "package_name": identity.package_name, "publisher": identity.publisher}), encoding="utf-8")
    monkeypatch.setattr(windows_update, "identity_path", lambda: stamped)
    monkeypatch.setattr(releases, "running_version", lambda *_: "0.1.2")
    monkeypatch.setenv("ROLEBAND_STATE_DIR", str(state))
    return windows_update


def _full_disk() -> OSError:
    error = OSError(28, "No space left on device")
    error.winerror = 112  # type: ignore[attr-defined]
    return error


@windows_only
@pytest.mark.parametrize(("failure", "step", "kind"), [
    (ReleaseError("The download is not the signed release"), "download", "check"),
    (OSError("The connection was reset"), "download", "download"),
    (httpx.ConnectError("offline"), "download", "offline"),
    (httpx.ReadTimeout("the network went quiet"), "download", "offline"),
    ("interrupted", "download", "offline"),
    ("not available", "download", "download"),
    ("missing", "download", "missing"),
    (_full_disk(), "download", "space"),
    (ReleaseError("The installed version's release is not signed by this key"), "retain", "download"),
    (httpx.ConnectError("offline"), "retain", "offline"),
    # The way back's release is gone: the update could not be undone, but the offer itself is still published.
    ("missing", "retain", "download"),
    (windows_updates.RateLimited(NOW + 60), "retain", "download"),
])
def test_a_failed_download_says_what_stopped_it(state, identity, feed, monkeypatch, capsys, failure, step, kind):
    from tracker.platform import windows_packages

    windows_update = _download_command(state, identity, feed, monkeypatch)
    failure = {"interrupted": windows_packages.DownloadInterrupted("The package download was interrupted"),
               "not available": windows_packages.DownloadIncomplete("The package is not available"),
               "missing": windows_updates.ReleaseMissing("The package is not published")}.get(failure, failure)
    downloads = []

    def fail(*_args, **_kwargs):
        raise failure

    monkeypatch.setattr(windows_packages, "retain_running", fail if step == "retain" else lambda *_args, **_kwargs: None)
    monkeypatch.setattr(windows_packages, "download", fail if step == "download" else lambda *args, **_kwargs: downloads.append(args))
    assert windows_update.main(["download", "--state", str(state)]) == 1
    answer = json.loads(capsys.readouterr().out)
    assert (answer["status"], answer["kind"]) == ("failed", kind)
    assert not downloads, "without the way back, the update is not downloaded"


def _keep(state, identity, feed, version):
    """Keep `version`'s verified package, downloaded from the feed as an update is."""
    from tracker.platform import windows_packages
    from tracker.platform.windows_release import verify_offer

    if version not in feed.releases:
        feed.publish(version)
    signed = tuple(feed.releases[version][name] for name in names(version)[1:])
    offer = verify_offer(identity, "0.0.0", *signed)
    return windows_packages.download(state, identity, offer, signed, "0.1.2", transport=feed.transport)


@windows_only
@pytest.mark.parametrize(("kept", "unverified", "packages"), [
    ((), (), 2), (("0.1.2",), (), 1), (("0.1.2", "0.1.3"), (), 0),
    # A file under a release's name that is not its verified package is fetched again, so it needs the room.
    ((), ("0.1.2",), 2),
])
def test_a_download_without_room_for_itself_and_its_install_is_not_started(state, identity, feed, monkeypatch, capsys,
                                                                            kept, unverified, packages):
    import shutil

    from tracker.platform import windows_packages

    windows_update = _download_command(state, identity, feed, monkeypatch)
    offer = windows_updates.stored_offer(state, identity, "0.1.2")[0]
    for version in kept:
        _keep(state, identity, feed, version)
    windows_packages.folder(state).mkdir(exist_ok=True)
    for version in unverified:
        (windows_packages.folder(state) / names(version)[0]).write_bytes(b"kept")
    needed = offer.bytes * (packages + 1) + windows_update._SPACE_MARGIN
    started = []
    monkeypatch.setattr(windows_packages, "retain_running", lambda *args, **_kwargs: started.append(args))
    monkeypatch.setattr(windows_packages, "download", lambda *args, **_kwargs: started.append(args) or Path("kept.msix"))
    usage = shutil.disk_usage(state)

    monkeypatch.setattr(shutil, "disk_usage", lambda _path: usage._replace(free=needed - 1))
    assert windows_update.main(["download", "--state", str(state)]) == 1
    answer = json.loads(capsys.readouterr().out)
    assert (answer["status"], answer["kind"], answer["needed"]) == ("failed", "space", needed)
    assert not started, "nothing is fetched, so a full disk is not filled further"

    monkeypatch.setattr(shutil, "disk_usage", lambda _path: usage._replace(free=needed))
    assert windows_update.main(["download", "--state", str(state)]) == 0, capsys.readouterr().out
    assert len(started) == 2, "with the room it needs, the way back is kept and the update downloaded"


@windows_only
def test_a_download_reports_its_progress_over_both_packages_on_stderr(state, identity, feed, monkeypatch, capsys):
    from tracker.platform import windows_packages

    windows_update = _download_command(state, identity, feed, monkeypatch)
    offer = windows_updates.stored_offer(state, identity, "0.1.2")[0]
    way_back = offer.bytes // 2

    def retain(*_args, progress, **_kwargs):
        progress(0, way_back)
        progress(way_back, way_back)

    def fetch(*_args, progress, **_kwargs):
        progress(offer.bytes // 4, offer.bytes)
        progress(offer.bytes, offer.bytes)
        return Path("update.msix")

    monkeypatch.setattr(windows_packages, "retain_running", retain)
    monkeypatch.setattr(windows_packages, "download", fetch)
    assert windows_update.main(["download", "--state", str(state)]) == 0
    captured = capsys.readouterr()
    lines = [json.loads(line) for line in captured.err.splitlines()]
    assert json.loads(captured.out)["status"] == "downloaded", "stdout stays one answer"
    assert lines[0]["total"] == way_back + offer.bytes, "the update counts in the total while the way back arrives"
    assert lines[-1] == {"received": way_back + offer.bytes, "total": way_back + offer.bytes}
    assert all(line["received"] <= line["total"] for line in lines)


@windows_only
def test_a_kept_way_back_leaves_only_the_update_in_the_progress(state, identity, feed, monkeypatch, capsys):
    from tracker.platform import windows_packages

    windows_update = _download_command(state, identity, feed, monkeypatch)
    offer = windows_updates.stored_offer(state, identity, "0.1.2")[0]

    def fetch(*_args, progress, **_kwargs):
        progress(offer.bytes, offer.bytes)
        return Path("update.msix")

    monkeypatch.setattr(windows_packages, "retain_running", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(windows_packages, "download", fetch)
    assert windows_update.main(["download", "--state", str(state)]) == 0
    lines = [json.loads(line) for line in capsys.readouterr().err.splitlines()]
    assert lines[-1] == {"received": offer.bytes, "total": offer.bytes}


@windows_only
def test_a_build_without_an_update_identity_reports_its_status_as_unavailable(tmp_path):
    from tracker.platform.windows_private import private_directory

    state = tmp_path / "state"
    private_directory(state)
    result = _desktop(state, "status")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["status"] == "unavailable"
