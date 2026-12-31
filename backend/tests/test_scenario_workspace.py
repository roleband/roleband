"""The scenario workspace: a whole made-up job search, built by the app's own code and read back through its API.

One test builds the workspace and asks every scenario of the catalogue, because
building it is the expensive part. It then breaks the database under a few
scenarios and asks again: a check that cannot fail measures nothing. The rest
hold what the build stands on (the clock, the guards, the shape of the texts)
and need no workspace.
"""

from __future__ import annotations

import json
import os
import re
import signal
import statistics
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import delete, func, select, update

from scripts import scenario_workspace
from scripts.scenarios import boards, documents, environment, search
from scripts.scenarios.build import build
from scripts.scenarios.catalogue import SCENARIOS, Scenario
from scripts.scenarios.checks import address, check, report
from scripts.scenarios.clock import StoryClock
from scripts.scenarios.employers import EMPLOYERS
from scripts.scenarios.pay import PAY_CASES
from scripts.scenarios.postings import BY_KEY, FIRST_SCAN, POSTINGS, SCAN_DAYS
from tests.conftest import posix_processes
from tests.factories import make_job
from tracker import osnotify
from tracker.agents import role_documents
from tracker.company_directory import directory
from tracker.config import Settings, get_settings
from tracker.db.models import (
    AppSetting,
    DemandMetric,
    Favorite,
    Job,
    JobFeedback,
    JobLineageLink,
    PursuitOffer,
    TrackedCompany,
)
from tracker.picks import background
from tracker.platform.util import html_to_text
from tracker.semantic import embed

pytestmark = pytest.mark.usefixtures("no_escape")


@pytest.fixture
def midday(monkeypatch) -> ZoneInfo:
    """A zone where it is about noon now, so a test run at midnight still has a today."""
    ahead = 12 - datetime.now(UTC).hour
    # The names count the other way: Etc/GMT-3 is three hours ahead of UTC.
    zone = ZoneInfo(f"Etc/GMT{-ahead:+d}" if ahead else "Etc/GMT")
    monkeypatch.setenv("TZ", zone.key)
    return zone


# --------------------------------------------------------------------------- #
# The whole workspace
# --------------------------------------------------------------------------- #

@pytest.mark.asyncio
async def test_every_scenario_holds_and_a_broken_one_is_named(
    api_client, db_session, scratch_scope, monkeypatch, tmp_path, midday
):
    monkeypatch.setattr(role_documents, "DATA_DIR", tmp_path)
    monkeypatch.setattr(background, "DATA_DIR", tmp_path)
    settings = get_settings()
    monkeypatch.setattr(embed, "_model", boards.HashedWords(settings.embedding_dim))

    made = await build(api_client, db_session.bind, settings, zone=midday)

    results = await check(made.person)
    assert not [one for one in results if one.fails], report(results)
    assert {one.scenario.id for one in results if one.outcome == "gap"} == {one.id for one in SCENARIOS if one.gap}
    # Every link of the walkthrough names a posting the build made.
    assert all(["{" not in await address(made.person, one) for one in SCENARIOS])
    # Nothing here can be mistaken for a real vacancy, or scanned as one.
    assert not await db_session.scalar(select(func.count()).select_from(Job).where(~Job.req_id.startswith("SYNTH-")))
    followed = set(await db_session.scalars(select(TrackedCompany.slug).where(TrackedCompany.enabled.is_(True))))
    assert followed <= {employer.slug for employer in EMPLOYERS}

    # Each damage below is one a real defect could do, and only its own scenarios say so.
    job = {key: await made.person.job(key) for key in ("pay-pounds", "closed", "search-saved")}
    await db_session.execute(update(Job).where(Job.id == job["pay-pounds"]).values(disclosed_currency="USD"))
    await db_session.execute(update(Job).where(Job.id == job["closed"]).values(status="open", closed_at=None))
    await db_session.execute(delete(Favorite).where(Favorite.job_id == job["search-saved"]))
    await db_session.execute(delete(PursuitOffer))
    await db_session.execute(delete(JobFeedback))
    await db_session.execute(delete(JobLineageLink).where(JobLineageLink.status == "pending"))
    await db_session.execute(delete(AppSetting).where(AppSetting.key == "pay_floor"))
    await db_session.commit()

    broken = {one.scenario.id for one in await check(made.person) if one.fails}
    assert {"pay-pounds", "closed", "radar-closed", "considering", "offer-public", "offer-private", "offer-lapsed",
            "radar-hidden", "duplicates", "direction"} <= broken
    assert not broken & {"pay-base-range", "board", "round-loop", "text-long", "drafts", "activity"}


@pytest.mark.asyncio
async def test_a_gap_that_closed_fails_until_its_mark_is_taken_off():
    async def right(_look) -> str | None:
        return None

    async def wrong(_look) -> str | None:
        return "still wrong"

    async def down(_look) -> str | None:
        raise RuntimeError("the app answered 500")

    def one(name: str, holds) -> Scenario:
        return Scenario(name, "Pay", name, "/", "", holds, gap="A known difference.", wrong_today="still wrong")

    results = await check(None, [one("fixed", right), one("open", wrong), one("down", down)])  # type: ignore[arg-type]

    # A gap excuses the one wrong answer it names, never another failure of the same page.
    assert [(found.scenario.id, found.outcome, found.fails) for found in results] == [
        ("fixed", "closed", True), ("open", "gap", False), ("down", "broken", True),
    ]


# --------------------------------------------------------------------------- #
# The clock
# --------------------------------------------------------------------------- #

@pytest.mark.asyncio
async def test_a_beat_is_dated_in_the_past_and_the_days_it_names_are_left_alone(db_session, midday):
    clock = StoryClock(db_session.bind, datetime.now(UTC), midday)
    tomorrow = clock.on(1, 9)
    earlier = make_job("earlier")
    db_session.add(earlier)
    await db_session.commit()
    before = earlier.first_seen

    async with clock.at(clock.on(-20, 9)):
        db_session.add(make_job("then", first_seen=datetime.now(UTC), posted_at=tomorrow))
        await db_session.commit()

    db_session.expire_all()
    then = await db_session.scalar(select(Job).where(Job.req_id == "then"))
    assert abs(then.first_seen - clock.on(-20, 9)) < timedelta(seconds=5)
    assert then.posted_at == tomorrow, "a day the beat named is not a stamp of the beat"
    assert (await db_session.scalar(select(Job).where(Job.req_id == "earlier"))).first_seen == before


@pytest.mark.asyncio
async def test_the_age_a_scan_stored_ends_at_the_scan(db_session, midday):
    """A posting read for the last time ten days ago was open until then, not until today."""
    clock = StoryClock(db_session.bind, datetime.now(UTC), midday)
    db_session.add(make_job("closed", first_seen=clock.on(-30, 9), last_seen=clock.on(-30, 9)))
    db_session.add(make_job("not scanned", first_seen=clock.on(-30, 9), last_seen=clock.on(-20, 9), total_days_open=7))
    await db_session.commit()

    async with clock.at(clock.on(-10, 9)):
        # A moment sooner than the first scan reached it, which is still the same number of days.
        sooner = datetime.now(UTC) - timedelta(milliseconds=500)
        await db_session.execute(update(Job).where(Job.req_id == "closed").values(last_seen=sooner, total_days_open=30))
        await db_session.commit()

    ages = dict((await db_session.execute(select(Job.req_id, Job.total_days_open))).all())
    assert ages == {"closed": 20, "not scanned": 7}


@pytest.mark.asyncio
async def test_a_daily_figure_written_after_midnight_takes_the_storys_day(db_session, midday):
    clock = StoryClock(db_session.bind, datetime.now(UTC), midday)
    midnight = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    db_session.add(DemandMetric(metric_date=midnight, company="acme", family="software_engineering", location_group="all"))
    await db_session.commit()
    moment = clock.on(-20, 9)

    await clock._move(midnight - timedelta(seconds=1), midnight + timedelta(seconds=1), moment)

    written = await db_session.scalar(select(DemandMetric.metric_date).execution_options(populate_existing=True))
    assert written == moment.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


@pytest.mark.parametrize("at", [(9, 0, 0), (22, 0, 0), (23, 55, 0), (23, 59, 30)])
def test_the_interview_today_is_later_today_however_late_it_is(at):
    zone = ZoneInfo("America/New_York")
    now = datetime(2026, 12, 25, *at, tzinfo=zone)

    soon = search._soon(StoryClock(None, now, zone))

    assert soon > now
    assert soon.astimezone(zone).date() == now.date()


# --------------------------------------------------------------------------- #
# The guards
# --------------------------------------------------------------------------- #

def test_a_folder_with_anything_else_in_it_is_refused(tmp_path):
    (tmp_path / "theirs").mkdir()
    (tmp_path / "theirs" / "cv.pdf").write_bytes(b"mine")

    with pytest.raises(environment.NotAWorkspace, match="did not make"):
        environment.claim(tmp_path / "theirs")

    environment.claim(tmp_path / "new")
    (tmp_path / "new" / "pg").mkdir()
    environment.claim(tmp_path / "new")  # its own, however full


def test_an_installed_apps_data_is_refused(monkeypatch, tmp_path):
    monkeypatch.setattr("tracker.platform.paths.installed_data_roots", lambda: (tmp_path / "installed",))

    with pytest.raises(environment.NotAWorkspace, match="installed app"):
        environment.claim(tmp_path / "installed" / "scenarios")


def test_a_build_that_stops_half_way_does_not_pass_for_a_finished_one(monkeypatch, tmp_path):
    environment.claim(tmp_path / "w")
    environment.write_marker(tmp_path / "w", {"built_on": "2026-01-01"})
    monkeypatch.setattr(scenario_workspace, "_build", lambda home: 1)

    assert scenario_workspace.main(["build", "--home", str(tmp_path / "w")]) == 1

    assert environment.read_marker(tmp_path / "w") == {}


def test_a_workspace_of_another_day_is_not_judged(tmp_path, capsys):
    environment.claim(tmp_path / "w")
    environment.write_marker(tmp_path / "w", {"built_on": "2026-01-01"})

    assert scenario_workspace.main(["check", "--home", str(tmp_path / "w")]) == 1
    assert "Built on 1 January" in capsys.readouterr().err


#: Prints the database a workspace program would reach, asked the way each of them
#: starts, without starting a server.
_WHERE = """
from scripts.scenarios.environment import ignore_env_file
from tracker import config
config.Settings.model_config["env_file"] = {env_file!r}
ignore_env_file()
found = config.get_settings()
print(found.db_embedded, found.database_url_override or None, found.db_pgdata, found.postgres_host, found.anthropic_api_key)
"""


def test_a_contributors_own_settings_never_reach_the_workspace(monkeypatch, tmp_path):
    """Another server named in the shell or in `backend/.env` would have its database dropped."""
    theirs = {"ROLEBAND_DB_EMBEDDED": "false", "ROLEBAND_POSTGRES_HOST": "db.team.test", "ROLEBAND_ANTHROPIC_API_KEY": "k",
              "ROLEBAND_DATABASE_URL": "postgresql://db.team.test/roleband"}
    for name, value in theirs.items():
        monkeypatch.setenv(name, value)
    (tmp_path / "env").write_text("".join(f"{name}={value}\n" for name, value in theirs.items()))
    given = environment.environment(tmp_path / "w")
    monkeypatch.undo()  # this test starts an interpreter, which `no_escape` refuses

    done = subprocess.run([sys.executable, "-c", _WHERE.format(env_file=str(tmp_path / "env"))], env=given,
                          cwd=environment.BACKEND, capture_output=True, text=True, timeout=120)

    assert done.stdout.split() == ["True", "None", str(tmp_path / "w" / "pg"), "localhost", "None"], done.stderr[-2000:]


#: Runs one of the workspace's own programs as the command does, with an env file of the test's.
_PROGRAM = """
import sys
from tracker.config import Settings
Settings.model_config["env_file"] = {env_file!r}
from scripts.scenarios import program
raise SystemExit(program.main(["program", {command!r}]))
"""


def _program(command: str, given: dict[str, str], env_file: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-c", _PROGRAM.format(env_file=env_file, command=command)], env=given,
                          cwd=environment.BACKEND, capture_output=True, text=True, timeout=120)


@pytest.mark.parametrize("wrong", [
    {"ROLEBAND_DATABASE_URL": "postgresql+asyncpg://db.team.test/roleband_scenarios"},
    {"ROLEBAND_POSTGRES_DB": "roleband"},
    {"ROLEBAND_DB_EMBEDDED": "false"},
    {"ROLEBAND_PGDATA": "elsewhere"},
], ids=lambda wrong: next(iter(wrong)))
def test_a_build_pointed_at_any_other_database_refuses_before_it_connects(monkeypatch, tmp_path, wrong):
    """What `build` replaces is proved by the settings it resolves, not by who started it."""
    environment.claim(tmp_path / "w")
    if "ROLEBAND_PGDATA" in wrong:
        wrong = {"ROLEBAND_PGDATA": str(tmp_path / "elsewhere" / "pg")}
    given = {**environment.environment(tmp_path / "w"), **wrong}
    monkeypatch.undo()  # this test starts an interpreter, which `no_escape` refuses

    done = _program("build", given)

    assert done.returncode != 0
    assert "NotAWorkspace: This is not a scenario workspace's database" in done.stderr, done.stderr[-2000:]
    assert not (tmp_path / "w" / "pg").exists() and not (tmp_path / "elsewhere").exists()


def test_a_program_of_the_workspace_reads_no_env_file(monkeypatch, tmp_path):
    environment.claim(tmp_path / "w")
    (tmp_path / "env").write_text("ROLEBAND_DATABASE_URL=postgresql+asyncpg://db.team.test/roleband\n")
    given = {name: value for name, value in environment.environment(tmp_path / "w").items() if name != "ROLEBAND_DATABASE_URL"}
    monkeypatch.undo()  # this test starts an interpreter, which `no_escape` refuses

    done = _program("stop", given, env_file=str(tmp_path / "env"))

    assert done.returncode == 0, done.stderr[-2000:]


def test_stop_leaves_a_program_that_took_the_servers_old_process_number(monkeypatch, tmp_path):
    """After a restart of the machine, the number in the lock file can be anyone's."""
    environment.claim(tmp_path / "w")
    pgdata = tmp_path / "w" / "pg"
    pgdata.mkdir()
    given = environment.environment(tmp_path / "w")
    monkeypatch.undo()  # this test starts an interpreter, which `no_escape` refuses
    bystander = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    try:
        (pgdata / "postmaster.pid").write_text(f"{bystander.pid}\n{pgdata}\n1700000000\n5432\n{pgdata}\n\n\nready\n")

        done = _program("stop", given)

        assert done.returncode == 0, done.stderr[-2000:]
        assert bystander.poll() is None
    finally:
        bystander.kill()
        bystander.wait()


#: Runs one command as npm runs a script, through a shell that waits for it, and
#: says the process number of what the shell is running.
_WAITING = """
import sys
from pathlib import Path
from scripts import scenario_workspace as command
command._stop_on_a_signal()
script = "import os, time; print(os.getpid(), flush=True); time.sleep(120)"
command._finish(["/bin/sh", "-c", f"'{sys.executable}' -c '{script}' && true"], cwd=Path.cwd(), env=None)
"""


@posix_processes
def test_a_stopped_command_stops_everything_it_started(monkeypatch):
    monkeypatch.undo()  # this test starts an interpreter, which `no_escape` refuses
    command = subprocess.Popen([sys.executable, "-c", _WAITING], cwd=environment.BACKEND, stdout=subprocess.PIPE, text=True)
    assert command.stdout is not None
    running = int(command.stdout.readline())

    command.terminate()

    assert command.wait(timeout=30) == 128 + signal.SIGTERM
    with pytest.raises(ProcessLookupError):
        os.kill(running, 0)


@posix_processes
def test_a_server_that_cannot_start_takes_the_others_down(monkeypatch, tmp_path):
    monkeypatch.undo()  # this test starts an interpreter, which `no_escape` refuses
    started: list[subprocess.Popen[bytes]] = []
    start = subprocess.Popen

    def first_only(command, **options):
        if started:
            raise OSError("no more processes")
        started.append(start([sys.executable, "-c", "import time; time.sleep(120)"], start_new_session=True))
        return started[0]

    monkeypatch.setattr(scenario_workspace, "_npm", lambda: "npm")
    monkeypatch.setattr(subprocess, "Popen", first_only)

    with pytest.raises(OSError, match="no more processes"), scenario_workspace._served(tmp_path, 8391, 5391):
        pass

    assert started[0].poll() is not None


@pytest.mark.parametrize("use", ["build", "serve", "walk"])
@pytest.mark.parametrize("command", ["build", "stop"])
def test_a_workspace_in_use_keeps_its_database_and_its_record(tmp_path, capsys, command, use):
    environment.claim(tmp_path / "w")
    environment.write_marker(tmp_path / "w", {"built_on": "2026-01-01"})
    (tmp_path / "w" / "state").mkdir()

    with scenario_workspace._using(tmp_path / "w", use):
        assert scenario_workspace.main([command, "--home", str(tmp_path / "w")]) == 1

    assert "is in use" in capsys.readouterr().err
    assert (tmp_path / "w" / "state").is_dir()
    assert environment.read_marker(tmp_path / "w") == {"built_on": "2026-01-01"}


def test_kept_vectors_that_were_cut_off_are_asked_for_again(tmp_path):
    class Model:
        tier = "t"

        def encode(self, texts, kind):
            return [[float(len(text))] for text in texts]

    kept = tmp_path / "vectors.json"
    kept.write_text('{"a": [0.1, 0.')

    model = boards.RememberedModel(Model(), kept)
    assert model.encode(["four"], "passage") == [[4.0]]
    model.keep()

    assert list(json.loads(kept.read_text()).values()) == [[4.0]]
    assert [one.name for one in tmp_path.iterdir()] == ["vectors.json"]


def test_the_shells_locale_is_the_one_setting_kept(monkeypatch, tmp_path):
    monkeypatch.setenv("ROLEBAND_DB_LOCALE", "C.UTF-8")
    monkeypatch.setenv("ROLEBAND_ANTHROPIC_API_KEY", "k")

    given = environment.environment(tmp_path)

    assert given["ROLEBAND_DB_LOCALE"] == "C.UTF-8"
    assert "ROLEBAND_ANTHROPIC_API_KEY" not in given


def test_search_compares_words_until_there_are_weights(tmp_path):
    models = tmp_path / "state" / "models"
    models.mkdir(parents=True)
    (models / "provision.json").write_text('{"tier": "fp32"}')
    assert environment.environment(tmp_path)["ROLEBAND_SEARCH_SEMANTIC_ENABLED"] == "false"

    (models / "model.onnx").write_bytes(b"w" * 200_000)
    assert "ROLEBAND_SEARCH_SEMANTIC_ENABLED" not in environment.environment(tmp_path)


def test_the_borrowed_model_is_never_written_through(monkeypatch, tmp_path):
    """The app keeps the size in use, and a file's checked hash, beside the weights."""
    theirs = tmp_path / "checkout" / "data" / "models"
    (theirs / "vendor" / "model").mkdir(parents=True)
    weights = theirs / "vendor" / "model" / "model.onnx"
    weights.write_bytes(b"w" * 200_000)
    (theirs / "provision.json").write_text('{"tier": "fp32"}')
    monkeypatch.setattr(environment, "ROOT", tmp_path / "checkout")

    assert environment.borrow_model(tmp_path / "w")
    ours = tmp_path / "w" / "state" / "models"
    assert (ours / "vendor" / "model" / "model.onnx").read_bytes() == weights.read_bytes()
    (ours / "provision.json").write_text('{"tier": "int8"}')
    (ours / "vendor" / "model" / "model.onnx.sha256.ok").write_text("x")
    (ours / "vendor" / "model" / "model.onnx").unlink()

    assert (theirs / "provision.json").read_text() == '{"tier": "fp32"}'
    assert [one.name for one in weights.parent.iterdir()] == ["model.onnx"]


def test_every_setting_the_workspace_is_kept_apart_by_is_one_the_app_reads(tmp_path):
    """A renamed setting would leave the workspace on the person's own database without a word."""
    names = {f"ROLEBAND_{name.upper()}" for name in Settings.model_fields} | {
        str(field.validation_alias) for field in Settings.model_fields.values() if field.validation_alias
    }
    # Read by the platform itself, before there are settings.
    names |= {"ROLEBAND_STATE_DIR", "ROLEBAND_CACHE_DIR", "ROLEBAND_PLUGINS_DIR", "ROLEBAND_SECRET_KEY_FILE",
              "CLAUDE_CONFIG_DIR", "CODEX_HOME", "PYTHONPATH"}

    given = {name: value for name, value in environment.environment(tmp_path).items()
             if name.startswith("ROLEBAND_") or name in names}

    assert set(given) <= names
    assert given["ROLEBAND_DATABASE_URL"] == ""
    for name in ("ROLEBAND_PGDATA", "ROLEBAND_STATE_DIR", "ROLEBAND_CACHE_DIR", "ROLEBAND_SECRET_KEY_FILE",
                 "CLAUDE_CONFIG_DIR", "CODEX_HOME"):
        assert given[name].startswith(str(tmp_path)), name


#: Leaves one alert for the app, as a new top pick does. Run in its own interpreter:
#: the suite silences the same function for every test.
_ALERT = """
from tracker import osnotify
print(osnotify.notify("New top pick", "made up"))
"""


@pytest.mark.parametrize(("which", "left"), [("app", 1), ("workspace", 0)])
def test_a_made_up_pick_never_reaches_the_persons_desktop(monkeypatch, tmp_path, which, left):
    """The app's own engine leaves the alert, which is the control: without it, a
    workspace that is quiet because nothing reads that variable would pass too."""
    monkeypatch.undo()  # this test starts an interpreter, which `no_escape` refuses
    alerts = tmp_path / "alerts"
    monkeypatch.setenv(osnotify.ALERTS_ENV, str(alerts))
    given = environment.environment(tmp_path / "home") if which == "workspace" else {
        **os.environ, "PYTHONPATH": str(environment.BACKEND)}

    done = subprocess.run([sys.executable, "-c", _ALERT], cwd=environment.BACKEND, capture_output=True, text=True,
                          env=given, timeout=120)

    assert done.stdout.split() == [str(bool(left))], done.stderr[-2000:]
    assert len(list(alerts.glob("*.json"))) == left


def test_every_program_of_the_workspace_leaves_the_env_file_alone():
    programs = [environment.BACKEND / "scripts" / "scenario_workspace.py",
                *(environment.BACKEND / "scripts" / "scenarios").glob("*.py")]
    past_it = [path.name for path in programs if path.name != "served.py"
            and re.search(r"from tracker\.api\.app import|tracker\.api\.app:app", path.read_text(encoding="utf-8"))]
    assert past_it == []


# --------------------------------------------------------------------------- #
# The made-up world
# --------------------------------------------------------------------------- #

def test_the_catalogue_names_each_scenario_once_and_covers_every_pay_sentence():
    ids = [one.id for one in SCENARIOS]
    assert len(ids) == len(set(ids))
    assert {f"pay-{case.id}" for case in PAY_CASES} <= set(ids)
    assert len(BY_KEY) == len(POSTINGS)


def test_postings_are_as_long_as_real_ones():
    """Recorded postings run from about 50 words to over 2,000, most between 400 and 1,500."""
    words = [len((html_to_text(posting.html()) or "").split()) for posting in POSTINGS if posting.text is None]
    # Chinese is written without spaces, so its words cannot be counted this way.
    assert 450 <= statistics.median(words) <= 1500
    assert max(words) > 2000


def test_no_invented_employer_shares_a_name_with_one_the_app_knows():
    known = set(directory()) | {company.display.casefold() for company in directory().values()}
    for employer in EMPLOYERS:
        assert employer.slug not in known and employer.name.casefold() not in known, employer.name


def test_a_board_lists_a_posting_only_on_its_days():
    reopened = BY_KEY["reopened"]
    listed = [day for day in SCAN_DAYS if reopened.on_board(day)]
    assert listed == [-50, -43, -36, -29, -22, -4, -3, -2, -1, 0]
    raised = BY_KEY["edited-pay"]
    assert "240,000" in raised.as_of(FIRST_SCAN).html() and "262,000" in raised.as_of(0).html()


@pytest.mark.parametrize(("write", "opens"), [
    (documents.pdf, b"%PDF-1.4"), (documents.docx, b"PK"), (documents.odt, b"PK"), (documents.rtf, b"{\\rtf1"),
    (documents.markdown, b"# Robin"), (documents.plain, b"Robin"),
])
def test_a_document_is_a_real_file_and_the_same_one_every_time(write, opens):
    lines = documents.cv("Staff Engineer", long=True)
    assert write(lines).startswith(opens)
    assert write(lines) == write(lines)


def test_a_long_cv_takes_two_pages_and_an_empty_one_is_a_blank_page():
    assert b"/Count 2" in documents.pdf(documents.cv("Staff Engineer", long=True))
    assert b"/Count 1" in documents.pdf([])
