"""Desktop notifications: the alert files the RoleBand app takes and shows."""

from __future__ import annotations

import json
import stat
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from tracker import osnotify
from tracker.notifications.desktop import _show as show_banner

CONTRACT = json.loads(
    (Path(__file__).resolve().parents[2] / "launcher/windows/contracts/engine-alerts.json").read_text(encoding="utf-8")
)


@pytest.fixture
def commands(monkeypatch) -> list[list[str]]:
    """Every notifier command started; none actually runs."""
    started: list[list[str]] = []
    monkeypatch.setattr(subprocess, "run", lambda cmd, **_: started.append(list(cmd)))
    return started


def _alerts(folder: Path) -> list[Path]:
    return sorted(entry for entry in folder.glob("*.json") if not entry.name.startswith("."))


@pytest.fixture(params=["darwin", "win32"])
def platform(request, monkeypatch) -> str:
    monkeypatch.setattr(sys, "platform", request.param)
    return request.param


def test_the_engine_hands_the_alert_to_the_app_and_starts_no_program(platform, monkeypatch, commands, tmp_path):
    """A program the engine started, such as osascript, would be the notification's sender, and a click would open it."""
    folder = tmp_path / "alerts"
    monkeypatch.setenv(CONTRACT["environment"], str(folder))

    assert osnotify.notify("RoleBand", "Scan \"failed\" <again> & é", subtitle="Today", opens="/job/12")

    assert commands == []
    [alert] = _alerts(folder)
    record = json.loads(alert.read_text(encoding="utf-8"))
    assert set(record) == set(CONTRACT["example"])
    assert record["format"] == CONTRACT["format"]
    assert (record["title"], record["message"], record["subtitle"]) == ("RoleBand", "Scan \"failed\" <again> & é", "Today")
    assert record["opens"] == "/job/12"
    assert record["created_at"].endswith("+00:00")
    assert not list(folder.glob(".*")), "no partial file is left behind"


def test_a_banner_a_producer_posts_reaches_the_app_with_what_a_click_opens(monkeypatch, tmp_path):
    folder = tmp_path / "alerts"
    monkeypatch.setenv(osnotify.ALERTS_ENV, str(folder))

    show_banner("New top pick", "Staff Engineer at Acme", "/job/7")
    for thread in threading.enumerate():
        if thread.name == "desktop-banner":
            thread.join(timeout=10)

    [alert] = _alerts(folder)
    record = json.loads(alert.read_text(encoding="utf-8"))
    assert (record["title"], record["message"], record["opens"]) == ("New top pick", "Staff Engineer at Acme", "/job/7")


@pytest.mark.skipif(sys.platform == "win32", reason="Windows folders carry no POSIX mode")
def test_only_the_owner_reads_the_alerts_folder_on_a_shared_mac(monkeypatch, tmp_path):
    folder = tmp_path / "alerts"
    monkeypatch.setenv(osnotify.ALERTS_ENV, str(folder))

    assert osnotify.notify("New top pick", "Staff Engineer at Acme")

    assert stat.S_IMODE(folder.stat().st_mode) == 0o700


def test_windows_alerts_of_one_clock_tick_all_arrive_in_order(monkeypatch, commands, tmp_path):
    """Windows' clock can read the same for every alert of one watchdog pass."""
    folder = tmp_path / "alerts"
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv(osnotify.ALERTS_ENV, str(folder))
    monkeypatch.setattr(osnotify.time, "time_ns", lambda: 1_700_000_000_000_000_000)

    for message in ("first", "second", "third"):
        assert osnotify.notify("RoleBand", message)

    assert [json.loads(path.read_text(encoding="utf-8"))["message"] for path in _alerts(folder)] == [
        "first", "second", "third",
    ]


def test_an_engine_no_app_started_shows_nothing_and_does_not_fail(platform, monkeypatch, commands, tmp_path, caplog):
    caplog.set_level("DEBUG")
    monkeypatch.delenv(osnotify.ALERTS_ENV, raising=False)
    monkeypatch.chdir(tmp_path)

    assert osnotify.notify("New top pick", "Staff Engineer at Acme", subtitle="Acme", opens="/job/7") is False

    assert commands == []
    assert list(tmp_path.iterdir()) == []
    assert "not shown" in caplog.text and "Acme" not in caplog.text, "the log says it was skipped, not whose news it was"


def test_alerts_the_app_is_not_taking_stop_piling_up(monkeypatch, commands, tmp_path):
    folder = tmp_path / "alerts"
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv(osnotify.ALERTS_ENV, str(folder))
    for _ in range(osnotify.MAX_PENDING_ALERTS):
        assert osnotify.notify("RoleBand", "waiting")

    assert osnotify.notify("RoleBand", "one too many") is False

    assert len(_alerts(folder)) == osnotify.MAX_PENDING_ALERTS
    assert all(json.loads(path.read_text(encoding="utf-8"))["message"] == "waiting" for path in _alerts(folder))


def test_an_alert_of_any_length_stays_within_what_the_app_reads(monkeypatch, commands, tmp_path):
    """The app drops a file over the contract's size unshown; long words are cut instead, and the cut is shown."""
    folder = tmp_path / "alerts"
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv(osnotify.ALERTS_ENV, str(folder))
    assert osnotify.ALERT_MAX_BYTES == CONTRACT["max_bytes"]
    # Control characters are the longest once written as JSON (six bytes each).
    worst = "\x01" * 20_000

    assert osnotify.notify(worst, worst, subtitle=worst)

    [alert] = _alerts(folder)
    assert alert.stat().st_size <= CONTRACT["max_bytes"]
    record = json.loads(alert.read_text(encoding="utf-8"))
    assert record["message"].endswith("…") and record["title"].endswith("…") and record["subtitle"].endswith("…")
    assert osnotify.notify("RoleBand", "short")
    assert json.loads(_alerts(folder)[-1].read_text(encoding="utf-8"))["message"] == "short", "short words are kept whole"


def test_a_folder_that_cannot_be_written_is_logged_not_raised(monkeypatch, commands, tmp_path):
    blocker = tmp_path / "alerts"
    blocker.write_text("a file where the folder should be", encoding="utf-8")
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv(osnotify.ALERTS_ENV, str(blocker))

    assert osnotify.notify("RoleBand", "The scan failed.") is False
