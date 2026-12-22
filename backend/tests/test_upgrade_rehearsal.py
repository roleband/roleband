"""Rehearse upgrades on populated, isolated Postgres databases.

The baseline revision is the oldest supported schema. Its existing rows,
preferences and derived vectors must survive an upgrade to head. CI always
runs the rehearsal; locally ROLEBAND_REHEARSE_UPGRADE=1 enables it. The cluster
comes from the `baseline_database` fixture (`tests/upgrade_rehearsal.py`).
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
from pathlib import Path
from time import monotonic, sleep

import psycopg2
import pytest

from tests import skip_policy
from tests.upgrade_rehearsal import (
    BASELINE_REVISION,
    REHEARSAL_FLAG,
    rehearsal_enabled,
    require_own_pgdata,
    run_alembic,
)
from tracker.platform.embedded_db import EmbeddedDbError, run_psql

HASHED: tuple[tuple[str, tuple[str, ...], str], ...] = (
    (
        "jobs",
        (
            "company", "req_id", "dedupe_key", "title", "url", "status", "level_band",
            # By value: the amounts gain decimal places, and 180000.00 is 180000.
            "posted_at", "first_posted_at", "trim_scale(disclosed_base_min::numeric)",
            "trim_scale(disclosed_base_max::numeric)",
            "disclosed_currency", "disclosed_source",
        ),
        "id",
    ),
    ("scrape_runs", ("status", "jobs_seen", "jobs_new", "jobs_closed"), "id"),
    ("job_observations", ("job_id", "run_id", "title", "level_band", "locations", "payload"), "id"),
    ("job_lifecycle_events", ("job_id", "event_type", "detail"), "id"),
    ("favorites", ("job_id",), "id"),
    ("pursuits", ("job_id",), "id"),
    ("pursuit_events", ("pursuit_id", "actor", "event_type", "to_stage"), "id"),
    ("job_feedback", ("job_id", "verdict"), "id"),
    ("app_settings", ("key", "value"), "key"),
    (
        "role_catalog",
        (
            "role_group", "company", "count", "band_counts", "band_track_counts", "examples",
            "scope_cells", "domain_counts", "domain_examples",
        ),
        "id",
    ),
)

_SEED = """
insert into tracked_company (slug, display) values ('probeco', 'Probe Co');
insert into scrape_runs (status, jobs_seen, jobs_new, jobs_closed, per_source, drift_alerts)
  values ('success', 3, 1, 0, '{}'::jsonb, '[]'::jsonb);
insert into jobs (company, req_id, dedupe_key, title, url, locations, location_groups,
                  workplace_type, level_band, level_confidence, comp_currency, status,
                  total_days_open, repost_count, embedding)
  values ('probeco', 'REQ-1', 'probeco:REQ-1', 'Staff Engineer', 'https://example.test/1',
          '{"Remote"}', '{"remote"}', 'remote', 'L6', 'confirmed', 'USD', 'open', 4, 0,
          '@EMBEDDING@'::vector);
insert into job_observations (job_id, run_id, title, level_band, locations, payload)
  select j.id, r.id, 'Staff Engineer', 'L6', '{"Remote"}', '{}'::jsonb
  from jobs j, scrape_runs r;
insert into job_lifecycle_events (job_id, event_type, detail)
  select id, 'opened', '{}'::jsonb from jobs;
insert into favorites (job_id) select id from jobs;
insert into pursuits (job_id) select id from jobs;
insert into pursuit_events (pursuit_id, actor, event_type, to_stage)
  select id, 'user', 'stage_changed', 'applied' from pursuits;
insert into job_feedback (job_id, verdict) select id, 'not_for_me' from jobs;
insert into app_settings (key, value) values ('probe.setting', '{"on": true}'::jsonb);
update jobs set domains = '{payments_fintech,ai_ml}',
  posted_at = '2026-06-01 00:00:00+00', first_posted_at = '2026-05-01 00:00:00+00',
  disclosed_base_min = 180000, disclosed_base_max = 240000, disclosed_currency = 'USD',
  disclosed_source = 'connector';
-- A text-pass log for the band a connector read: its source must survive the log.
insert into ai_task_log (task_type, provider, availability_state, validation_result, job_id, meta)
  select 'disclosed_comp', 'deterministic', 'available', 'ok', id, '{"disclosed": true}'::jsonb
  from jobs;
update job_observations
  set payload = '{"source_facts": {"first_published_at": "2026-05-01T00:00:00+00:00"}}'::jsonb;
insert into app_settings (key, value)
  values ('enabled_domain_groups', '{"hidden": ["advertising", "finance_accounting"]}'::jsonb);
insert into role_catalog (role_group, company, count, band_counts, band_track_counts,
                          examples, scope_cells, domain_counts, domain_examples)
  values ('software_engineering', 'probeco', 1, '{"staff": 1}', '{}', '["Staff Engineer"]',
          '[{"band": "staff", "domains": ["payments_fintech", "ai_ml"], "count": 1}]',
          '{"payments_fintech": 1, "ai_ml": 1}', '{"ai_ml": ["Applied AI"]}');
"""

#: One rewrite per seeded column the digest must notice, with the table it lands in.
_REWRITES: tuple[tuple[str, str], ...] = (
    ("jobs", "update jobs set first_posted_at = null"),
    ("jobs", "update jobs set posted_at = posted_at + interval '1 day'"),
    ("jobs", "update jobs set disclosed_base_min = disclosed_base_min + 1"),
    ("jobs", "update jobs set disclosed_base_max = disclosed_base_max + 1"),
    ("jobs", "update jobs set disclosed_currency = 'EUR'"),
    ("jobs", "update jobs set disclosed_source = 'text'"),
    ("job_observations", "update job_observations set payload = '{}'::jsonb"),
    ("role_catalog", "update role_catalog set scope_cells = '[]'::jsonb"),
    ("role_catalog", "update role_catalog set domain_counts = '{}'::jsonb"),
    ("role_catalog", "update role_catalog set domain_examples = '{}'::jsonb"),
)


def _embedding_width(dsn: str, bin_dir: Path) -> int:
    kind = run_psql(
        dsn,
        bin_dir,
        "select format_type(atttypid, atttypmod) from pg_attribute "
        "where attrelid = 'jobs'::regclass and attname = 'embedding'",
    )
    found = re.search(r"\((\d+)\)", kind)
    assert found, f"could not read the embedding width from {kind!r}"
    return int(found.group(1))


def _seed(dsn: str, bin_dir: Path) -> int:
    width = _embedding_width(dsn, bin_dir)
    vector = "[" + ",".join("0.01" for _ in range(width)) + "]"
    # `.replace`, not `.format`: the seed is full of `'{}'::jsonb` and `'{"Remote"}'`,
    # every one of which str.format reads as a replacement field.
    run_psql(dsn, bin_dir, _SEED.replace("@EMBEDDING@", vector), timeout=None)
    return width


def _digest(dsn: str, bin_dir: Path) -> dict[str, str]:
    """One md5 per table over its seeded columns, in a fixed row order."""

    digest = {}
    for table, columns, order in HASHED:
        row = ", ".join(columns)
        digest[table] = run_psql(
            dsn,
            bin_dir,
            f"select coalesce(md5(string_agg(row({row})::text, chr(10) order by {order})), 'EMPTY') "
            f"from {table}",
        )
    return digest


def test_upgrading_a_populated_database_preserves_its_rows(baseline_database):
    env, dsn, bin_dir = baseline_database
    assert _seed(dsn, bin_dir) == 768
    before = _digest(dsn, bin_dir)
    assert all(value != "EMPTY" for value in before.values())

    result = run_alembic(env, "upgrade", "head")
    assert result.returncode == 0, (result.stderr + result.stdout)[-2000:]
    assert _digest(dsn, bin_dir) == before
    assert run_psql(dsn, bin_dir, "select domains::text from jobs") == "{payments_fintech,ai_ml}"
    assert run_psql(dsn, bin_dir, "select vector_dims(embedding) from jobs") == "768"
    assert (
        run_psql(dsn, bin_dir, "select count(*) from scrape_runs where process_group is not null")
        == "0"
    )

    result = run_alembic(env, "check")
    output = result.stdout + result.stderr
    assert result.returncode == 0, output[-2000:]
    assert "No new upgrade operations detected" in output, output[-2000:]


def test_upgrading_top_picks_keeps_old_runs_and_accepts_new_handoffs(baseline_database):
    env, dsn, bin_dir = baseline_database
    result = run_alembic(env, "upgrade", "a7c3e9d1b4f6")
    assert result.returncode == 0, result.stderr
    _seed(dsn, bin_dir)
    run_psql(dsn, bin_dir, """
        insert into pick_brief (version, status, body, made_by)
          values (1, 'active', '{}', 'person');
        insert into pick_run (id, brief_version, queue, outcome, finished_at, note)
          select 'run_closed', 1, jsonb_build_array(jsonb_build_array(id, 'h-first')),
                 'stopped', now(), 'The check stopped.'
          from jobs;
        insert into pick_verdict (job_id, content_hash, brief_version, verdict, pass_code, run_id)
          select id, 'h-first', 1, 'pass', 'not_better', 'run_closed' from jobs;
        insert into pick_run (id, brief_version, queue)
          select 'run_open', 1, jsonb_build_array(jsonb_build_array(id, 'h-second')) from jobs;
    """)
    old_rows = """
        select r.id, r.brief_version, r.queue, r.outcome, r.finished_at, r.note, v.verdict, v.pass_code
        from pick_run r left join pick_verdict v on v.run_id = r.id
        where r.id in ('run_closed', 'run_open') order by r.id
    """
    before = run_psql(dsn, bin_dir, old_rows)
    assert "stopped" in before and "not_better" in before and "h-second" in before

    result = run_alembic(env, "upgrade", "head")
    assert result.returncode == 0, result.stderr
    assert run_psql(dsn, bin_dir, old_rows) == before
    assert run_psql(dsn, bin_dir, "select tracks_delivery from pick_run order by id") == "f\nf"
    assert run_psql(dsn, bin_dir, "select count(*) from pick_delivery") == "0"
    run_psql(dsn, bin_dir, """
        insert into pick_run (id, brief_version) values ('run_old_writer', 1);
        insert into pick_run (id, brief_version, queue, tracks_delivery)
          select 'run_new', 1, jsonb_build_array(jsonb_build_array(id, 'h-second')), true from jobs;
        insert into pick_delivery (run_id, job_id, local_day)
          select 'run_new', id, '2026-11-27' from jobs;
    """)
    assert run_psql(dsn, bin_dir, """
        select id, tracks_delivery from pick_run where id in ('run_new', 'run_old_writer') order by id
    """) == "run_new|t\nrun_old_writer|f"
    assert run_psql(dsn, bin_dir, "select run_id, local_day from pick_delivery") == "run_new|2026-11-27"
    result = run_alembic(env, "check")
    assert result.returncode == 0 and "No new upgrade operations detected" in result.stdout, result.stderr
    # Named, not "-1": a later head would be the one step down.
    refused = run_alembic(env, "downgrade", "f6d8a3c2b7e1-1")
    assert refused.returncode and "Top picks deliveries would be lost" in refused.stderr
    assert run_psql(dsn, bin_dir, old_rows) == before
    assert run_psql(dsn, bin_dir, "select count(*) from pick_delivery") == "1"


def test_the_digest_notices_a_rewrite_of_each_seeded_column(baseline_database):
    """The negative control for the rehearsal: a column the digest missed would
    let a migration rewrite it while the upgrade test stays green."""

    _, dsn, bin_dir = baseline_database
    _seed(dsn, bin_dir)
    before = _digest(dsn, bin_dir)
    for table, rewrite in _REWRITES:
        run_psql(dsn, bin_dir, rewrite)
        after = _digest(dsn, bin_dir)
        assert {name for name in after if after[name] != before[name]} == {table}, rewrite
        before = after


@pytest.mark.parametrize("revision", ["93022d021230", "unknown_revision"])
def test_a_retired_or_unknown_revision_is_refused_without_rewriting_rows(
    baseline_database, revision
):
    env, dsn, bin_dir = baseline_database
    _seed(dsn, bin_dir)
    before = _digest(dsn, bin_dir)
    run_psql(dsn, bin_dir, f"update alembic_version set version_num = '{revision}'")

    result = run_alembic(env, "upgrade", "head")
    assert result.returncode != 0
    assert "Can't locate revision" in result.stdout + result.stderr
    assert _digest(dsn, bin_dir) == before
    assert run_psql(dsn, bin_dir, "select version_num from alembic_version") == revision


@pytest.mark.parametrize("target", ["base", "-1"])
def test_downgrading_the_baseline_refuses_to_delete_data(baseline_database, target):
    env, dsn, bin_dir = baseline_database
    _seed(dsn, bin_dir)
    before = _digest(dsn, bin_dir)
    result = run_alembic(env, "downgrade", target)
    assert result.returncode != 0
    assert "baseline cannot be downgraded" in result.stderr
    assert _digest(dsn, bin_dir) == before
    assert run_psql(dsn, bin_dir, "select version_num from alembic_version") == BASELINE_REVISION


_OBSERVATION = (
    "insert into external_comp_observation (provider, company_slug, source_level, total_amount,"
    " base_amount, equity_amount, bonus_amount, currency, snapshot_date, dedup_key)"
    " values ('probe', 'probeco', 'L5', {total}, 100000, 20000, 10000, '{currency}', '2026-10-01', 'k1')"
)


@pytest.mark.parametrize(
    ("currency", "total"), [("EUR", "130000"), ("USD", "null")], ids=["euros", "unknown-total"],
)
def test_a_downgrade_past_the_market_columns_refuses_pay_it_would_mislabel(
    baseline_database, currency, total
):
    """The old columns are named `*_usd` and hold every component: a report in
    euros would read as dollars, and an unknown total has no column to be."""
    env, dsn, bin_dir = baseline_database
    result = run_alembic(env, "upgrade", "f2a8d6c3b5e1")
    assert result.returncode == 0, (result.stderr + result.stdout)[-2000:]
    run_psql(dsn, bin_dir, _OBSERVATION.format(currency=currency, total=total))
    row = "select currency, total_amount from external_comp_observation"
    before = run_psql(dsn, bin_dir, row)

    result = run_alembic(env, "downgrade", "-1")
    assert result.returncode != 0
    assert "reported pay rows are not whole USD" in result.stderr
    assert run_psql(dsn, bin_dir, row) == before
    assert run_psql(dsn, bin_dir, "select version_num from alembic_version") == "f2a8d6c3b5e1"


def test_a_downgrade_past_plan_continuations_refuses_while_one_is_stored(baseline_database):
    """The older schema's kinds cannot hold a continuation, and the row is the
    plan's record of a scan: the downgrade stops and leaves it in place."""
    env, dsn, bin_dir = baseline_database
    result = run_alembic(env, "upgrade", "d3f9b1c7e5a2")
    assert result.returncode == 0, (result.stderr + result.stdout)[-2000:]
    run_psql(dsn, bin_dir, "insert into schedule_plan_runs (kind, started_at, companies, roster)"
                           " values ('continue', now(), 3, 10)")

    result = run_alembic(env, "downgrade", "-1")

    assert result.returncode != 0
    assert "continuations" in result.stderr
    assert run_psql(dsn, bin_dir, "select count(*) from schedule_plan_runs where kind = 'continue'") == "1"
    assert run_psql(dsn, bin_dir, "select version_num from alembic_version") == "d3f9b1c7e5a2"


@pytest.mark.parametrize(
    ("held", "write", "said"),
    [
        (
            "select count(*) from pursuit_comments",
            "insert into pursuit_comments (pursuit_id, actor, body) select id, 'user', 'Kept' from pursuits",
            "comments would be lost",
        ),
        (
            "select count(*) from pursuit_interviews",
            "insert into pursuit_interviews (pursuit_id, label, scheduled_at)"
            " select id, 'Screen', now() from pursuits",
            "interviews would be lost",
        ),
        (
            "select count(*) from pursuits where stage = 'accepted'",
            "update pursuits set stage = 'accepted'",
            "pursuits in a new ending would be lost",
        ),
    ],
    ids=["comment", "interview", "accepted"],
)
def test_a_downgrade_past_the_application_pipeline_refuses_what_it_would_lose(
    baseline_database, held, write, said
):
    """The older schema has no comments, no interviews and three fewer endings:
    the downgrade stops and every row the user wrote stays where it is."""
    env, dsn, bin_dir = baseline_database
    result = run_alembic(env, "upgrade", "a7d2f4c9e1b6")
    assert result.returncode == 0, (result.stderr + result.stdout)[-2000:]
    _seed(dsn, bin_dir)
    run_psql(dsn, bin_dir, write)

    result = run_alembic(env, "downgrade", "-1")

    assert result.returncode != 0
    assert said in result.stderr
    assert run_psql(dsn, bin_dir, held) == "1"
    assert run_psql(dsn, bin_dir, "select version_num from alembic_version") == "a7d2f4c9e1b6"


_STEPS_REVISION = "4597fa526e25"
_STEPS_PARENT = "75621deaf209"
_STEPS_TABLES = ("pursuits", "pursuit_steps", "notifications")
_REVISION_QUERY = "select version_num from alembic_version"
_ROWS_QUERY = "select coalesce(jsonb_agg(to_jsonb(t) order by id), '[]'::jsonb) from {table} t"
_STEP_REMINDER = """
insert into notifications
  (created_at, priority, category, title, body, job_id, source_type, source_id, read_at, dismissed_at, meta)
select '2026-06-02 09:00+00', 'high', 'pursuit_due', 'Follow up', 'Email the recruiter', job_id,
  '{source_type}', {source_id}, '2026-06-02 10:00+00', '2026-06-02 11:00+00',
  '{{"due_at": "2026-06-01T09:00:00+00:00", "days_overdue": 1}}'::jsonb
from pursuits
"""
_LEGACY_COLLISION = """
insert into notifications (created_at, priority, category, title, source_type, source_id, meta)
select now(), 'normal', 'pursuit_due', 'Existing reminder', 'pursuit', id, '{}'::jsonb from pursuits
"""


def _rows(dsn, bin_dir, table):
    return json.loads(run_psql(dsn, bin_dir, _ROWS_QUERY.format(table=table)))


def _seed_open_step_with_reminder(baseline_database):
    env, dsn, bin_dir = baseline_database
    result = run_alembic(env, "upgrade", _STEPS_REVISION)
    assert result.returncode == 0, (result.stderr + result.stdout)[-2000:]
    _seed(dsn, bin_dir)
    run_psql(dsn, bin_dir, """
        insert into pursuit_steps (pursuit_id, text, due)
        select id, 'Email the recruiter', '2026-06-01 09:00+00' from pursuits
    """)
    run_psql(dsn, bin_dir, _STEP_REMINDER.format(source_type="step", source_id="(select id from pursuit_steps)"))


@pytest.mark.parametrize(
    ("write", "said"),
    [
        (
            "update pursuit_steps set done_at = now()",
            "ticked next steps would be lost",
        ),
        (
            "insert into pursuit_steps (pursuit_id, text) select id, 'Second step' from pursuits",
            "pursuits with several next steps would be lost",
        ),
        (
            "insert into notifications (created_at, priority, category, title, source_type, source_id, meta)"
            " values (now(), 'high', 'pursuit_due', 'Detached reminder', 'step', 999999, '{}'::jsonb)",
            "orphaned step reminders",
        ),
        (_LEGACY_COLLISION, "legacy notification keys"),
    ],
    ids=["ticked", "several", "orphan", "collision"],
)
def test_a_downgrade_past_pursuit_steps_preserves_rows_on_refusal(baseline_database, write, said):
    env, dsn, bin_dir = baseline_database
    _seed_open_step_with_reminder(baseline_database)
    run_psql(dsn, bin_dir, write)
    held = [_rows(dsn, bin_dir, table) for table in _STEPS_TABLES]

    result = run_alembic(env, "downgrade", "-1")

    assert result.returncode != 0
    assert said in result.stderr, result.stderr
    assert run_psql(dsn, bin_dir, _REVISION_QUERY) == _STEPS_REVISION
    assert [_rows(dsn, bin_dir, table) for table in _STEPS_TABLES] == held


def test_pursuit_steps_downgrade_refuses_a_fixed_transaction_snapshot(baseline_database):
    env, dsn, bin_dir = baseline_database
    _seed_open_step_with_reminder(baseline_database)
    held = [_rows(dsn, bin_dir, table) for table in _STEPS_TABLES]
    run_psql(dsn, bin_dir, """
        do $$ begin
            execute format('alter database %I set default_transaction_isolation to %L',
                           current_database(), 'repeatable read');
        end $$
    """)

    result = run_alembic(env, "downgrade", "-1")

    assert result.returncode != 0
    assert "requires READ COMMITTED isolation" in result.stderr, result.stderr
    assert run_psql(dsn, bin_dir, _REVISION_QUERY) == _STEPS_REVISION
    assert [_rows(dsn, bin_dir, table) for table in _STEPS_TABLES] == held


def test_a_downgrade_past_pursuit_steps_runs_when_it_loses_nothing(baseline_database):
    env, dsn, bin_dir = baseline_database
    result = run_alembic(env, "upgrade", _STEPS_PARENT)
    assert result.returncode == 0, (result.stderr + result.stdout)[-2000:]
    run_psql(dsn, bin_dir, "select setval(pg_get_serial_sequence('pursuits', 'id'), 41, false)")
    _seed(dsn, bin_dir)
    run_psql(dsn, bin_dir, """
        update pursuits set next_action = 'Email the recruiter', next_action_due = '2026-06-01 09:00+00';
        insert into notifications (created_at, priority, category, title, source_type, source_id, meta)
        select now(), 'normal', 'pursuit_due', 'Quiet pursuit', 'quiet', id, '{}'::jsonb from pursuits
    """)
    run_psql(dsn, bin_dir, _STEP_REMINDER.format(source_type="pursuit", source_id="id"))
    quiet, reminder = _rows(dsn, bin_dir, "notifications")
    assert reminder["read_at"] is not None and reminder["dismissed_at"] is not None

    result = run_alembic(env, "upgrade", _STEPS_REVISION)
    assert result.returncode == 0, (result.stderr + result.stdout)[-2000:]
    (step,) = _rows(dsn, bin_dir, "pursuit_steps")
    assert step["id"] != reminder["source_id"]
    assert step["text"] == "Email the recruiter" and step["done_at"] is None
    assert datetime.fromisoformat(step["due"]) == datetime.fromisoformat(reminder["meta"]["due_at"])
    assert _rows(dsn, bin_dir, "notifications") == [
        quiet, {**reminder, "source_type": "step", "source_id": step["id"]}
    ]
    run_psql(dsn, bin_dir, """
        update pursuits set next_action = 'Stale mirror', next_action_due = null;
        insert into notifications (created_at, priority, category, title, source_type, source_id, meta)
        select now(), 'normal', 'other', 'Other category', 'pursuit', id, '{}'::jsonb from pursuits
    """)
    other = _rows(dsn, bin_dir, "notifications")[-1]

    result = run_alembic(env, "downgrade", "-1")

    assert result.returncode == 0, (result.stderr + result.stdout)[-2000:]
    assert run_psql(dsn, bin_dir, _REVISION_QUERY) == _STEPS_PARENT
    assert run_psql(dsn, bin_dir, "select to_regclass('pursuit_steps') is null") == "t"
    (pursuit,) = _rows(dsn, bin_dir, "pursuits")
    assert pursuit["next_action"] == "Email the recruiter"
    assert pursuit["next_action_due"] == step["due"]
    assert _rows(dsn, bin_dir, "notifications") == [quiet, reminder, other]


@pytest.mark.parametrize(
    ("table", "mode", "write", "said"),
    [
        (
            "pursuits", "share row exclusive",
            "insert into pursuit_steps (pursuit_id, text) select id, 'Concurrent step' from pursuits",
            "pursuits with several next steps would be lost",
        ),
        (
            "notifications", "row exclusive",
            "select s.id from pursuit_steps s join pursuits p on p.id = s.pursuit_id;" + _LEGACY_COLLISION,
            "legacy notification keys",
        ),
    ],
    ids=["step-writer", "notification-first"],
)
def test_pursuit_steps_downgrade_sees_a_write_committed_at_the_lock_barrier(
    baseline_database, table, mode, write, said
):
    env, dsn, bin_dir = baseline_database
    _seed_open_step_with_reminder(baseline_database)
    with (
        ThreadPoolExecutor(max_workers=1) as pool,
        closing(psycopg2.connect(dsn, options="-c statement_timeout=30s")) as writer,
        writer.cursor() as cursor,
    ):
        cursor.execute(f"lock table {table} in {mode} mode")
        downgrade = pool.submit(run_alembic, env, "downgrade", "-1")

        # The writer observes the migration's lock request from the transaction blocking it.
        deadline = monotonic() + 15
        while True:
            cursor.execute("""
                select exists (
                    select 1 from pg_locks
                    where relation = %s::regclass and not granted
                      and pg_backend_pid() = any(pg_blocking_pids(pid))
                )
            """, (table,))
            if cursor.fetchone()[0]:
                break
            assert not downgrade.done(), downgrade.result().stderr
            assert monotonic() < deadline, f"downgrade did not wait on {table}"
            sleep(0.01)

        cursor.execute(write)
        held = []
        for table_name in _STEPS_TABLES:
            cursor.execute(_ROWS_QUERY.format(table=table_name))
            held.append(cursor.fetchone()[0])
        writer.commit()
        result = downgrade.result(timeout=30)

    assert result.returncode != 0
    assert said in result.stderr, result.stderr
    assert run_psql(dsn, bin_dir, _REVISION_QUERY) == _STEPS_REVISION
    assert [_rows(dsn, bin_dir, table) for table in _STEPS_TABLES] == held


def test_keep_scanning_starts_off_and_a_downgrade_keeps_the_choice_once_made(baseline_database):
    """Every stored company takes "read when asked", how a company on a
    user-directed source was treated; once a person chose regular scans, the
    downgrade stops rather than drop that choice."""
    env, dsn, bin_dir = baseline_database
    result = run_alembic(env, "upgrade", "c085e66ad879")
    assert result.returncode == 0, (result.stderr + result.stdout)[-2000:]
    run_psql(dsn, bin_dir, "insert into tracked_company (slug, display, adapter, status, enabled, visible, source)"
                           " values ('acme-wd', 'Acme', 'workday', 'active', true, true, 'url')")
    result = run_alembic(env, "upgrade", "25104b83df6d")
    assert result.returncode == 0, (result.stderr + result.stdout)[-2000:]
    stored = "select scan_on_schedule, consent_fingerprint is null from tracked_company where slug = 'acme-wd'"
    assert run_psql(dsn, bin_dir, stored) == "f|t"

    run_psql(dsn, bin_dir, "update tracked_company set scan_on_schedule = true where slug = 'acme-wd'")
    result = run_alembic(env, "downgrade", "-1")
    assert result.returncode != 0
    assert "keep scanning" in result.stderr
    assert run_psql(dsn, bin_dir, "select version_num from alembic_version") == "25104b83df6d"

    run_psql(dsn, bin_dir, "update tracked_company set scan_on_schedule = false where slug = 'acme-wd'")
    result = run_alembic(env, "downgrade", "-1")
    assert result.returncode == 0, (result.stderr + result.stdout)[-2000:]
    assert run_psql(dsn, bin_dir, "select version_num from alembic_version") == "c085e66ad879"


def test_the_insights_window_indexes_come_and_go_without_touching_a_row(baseline_database):
    """The indexes Insights reads its window through: a closing note is found
    from the posting it names, and a downgrade drops only the indexes."""
    env, dsn, bin_dir = baseline_database
    _seed(dsn, bin_dir)
    before = _digest(dsn, bin_dir)
    result = run_alembic(env, "upgrade", "e9b4d1a6c3f8")
    assert result.returncode == 0, (result.stderr + result.stdout)[-2000:]
    indexes = (
        "select string_agg(indexname, ',' order by indexname) from pg_indexes where indexname in"
        " ('ix_jobs_first_seen', 'ix_jobs_closed_at', 'ix_job_lifecycle_events_closing_note')"
    )
    assert run_psql(dsn, bin_dir, indexes) == "ix_job_lifecycle_events_closing_note,ix_jobs_closed_at,ix_jobs_first_seen"
    run_psql(dsn, bin_dir, "insert into job_lifecycle_events (job_id, event_type, detail, created_at)"
                           " select id, 'closed', jsonb_build_object('listed_with', jsonb_build_array(id)), now()"
                           " from jobs order by id limit 1")
    naming = (
        "select count(*) from job_lifecycle_events e join jobs j on e.detail @>"
        " jsonb_build_object('listed_with', jsonb_build_array(j.id)) where e.event_type = 'closed'"
    )
    assert run_psql(dsn, bin_dir, naming) == "1"
    run_psql(dsn, bin_dir, "delete from job_lifecycle_events where detail ? 'listed_with'")

    result = run_alembic(env, "downgrade", "-1")
    assert result.returncode == 0, (result.stderr + result.stdout)[-2000:]
    assert run_psql(dsn, bin_dir, indexes) == ""
    assert _digest(dsn, bin_dir) == before


_ROUNDS_REVISION = "eba41c1e2124"
_ROUNDS_PARENT = "b8e4d1f6a2c9"
_ROUNDS_QUERY = (
    "select string_agg(label || ':' || position || ':' || calendar_uid || ':' || prepared::text, ','"
    " order by position) from pursuit_interviews where pursuit_id = (select min(id) from pursuits)"
)


def test_interview_rounds_take_their_place_in_date_order_and_keep_their_calendar_name(baseline_database):
    """Rounds stored with a date each take a place in the order they were
    scheduled, ties in the order added, and keep the calendar name their file
    was saved under. Afterwards a round can be written with no date, and the
    downgrade stops while one is stored rather than drop it."""
    env, dsn, bin_dir = baseline_database
    result = run_alembic(env, "upgrade", _ROUNDS_PARENT)
    assert result.returncode == 0, (result.stderr + result.stdout)[-2000:]
    _seed(dsn, bin_dir)
    # Added in another order than they were scheduled: the final round first,
    # then two rounds booked for the same moment.
    run_psql(dsn, bin_dir, (
        "insert into pursuit_interviews (pursuit_id, label, scheduled_at, all_day, notes)"
        " select min(id), 'Final', '2026-07-09 15:00+00', false, 'Bring the portfolio' from pursuits"
    ))
    run_psql(dsn, bin_dir, (
        "insert into pursuit_interviews (pursuit_id, label, scheduled_at, all_day)"
        " select min(id), 'Screen', '2026-07-01 00:00+00', true from pursuits"
    ))
    run_psql(dsn, bin_dir, (
        "insert into pursuit_interviews (pursuit_id, label, scheduled_at)"
        " select min(id), 'Technical', '2026-07-01 00:00+00' from pursuits"
    ))
    ids = run_psql(dsn, bin_dir, "select string_agg(id::text, ',' order by id) from pursuit_interviews").split(",")

    result = run_alembic(env, "upgrade", _ROUNDS_REVISION)
    assert result.returncode == 0, (result.stderr + result.stdout)[-2000:]

    final, screen, technical = ids
    assert run_psql(dsn, bin_dir, _ROUNDS_QUERY) == ",".join([
        f"Screen:1:interview-{screen}@roleband:[]",
        f"Technical:2:interview-{technical}@roleband:[]",
        f"Final:3:interview-{final}@roleband:[]",
    ])
    # What the rounds held before is read back as it was.
    assert run_psql(dsn, bin_dir, f"select notes from pursuit_interviews where id = {final}") == "Bring the portfolio"
    assert run_psql(dsn, bin_dir, f"select all_day from pursuit_interviews where id = {screen}") == "t"

    # A round with no date, after the others; a new round gets a fresh name.
    run_psql(dsn, bin_dir, (
        "insert into pursuit_interviews (pursuit_id, position, label, prepared)"
        " select min(id), 4, 'Team lunch', '[\"pay\"]' from pursuits"
    ))
    fresh = run_psql(dsn, bin_dir, "select calendar_uid from pursuit_interviews where label = 'Team lunch'")
    assert re.fullmatch(r"[0-9a-f-]{36}@roleband", fresh)
    # A date that changes keeps the round's place.
    run_psql(dsn, bin_dir, f"update pursuit_interviews set scheduled_at = '2026-08-01 10:00+00' where id = {screen}")
    assert run_psql(dsn, bin_dir, f"select position from pursuit_interviews where id = {screen}") == "1"
    for refused in (
        # An all-day round needs its day.
        "insert into pursuit_interviews (pursuit_id, position, label, all_day) select min(id), 5, 'X', true from pursuits",
        # Two rounds never share a place.
        "insert into pursuit_interviews (pursuit_id, position, label) select min(id), 2, 'X' from pursuits",
    ):
        with pytest.raises(EmbeddedDbError):
            run_psql(dsn, bin_dir, refused)

    result = run_alembic(env, "downgrade", "-1")
    assert result.returncode != 0
    assert "rounds with no date" in result.stderr
    assert run_psql(dsn, bin_dir, "select count(*) from pursuit_interviews where scheduled_at is null") == "1"
    assert run_psql(dsn, bin_dir, _REVISION_QUERY) == _ROUNDS_REVISION

    run_psql(dsn, bin_dir, "update pursuit_interviews set scheduled_at = '2026-08-02 12:00+00' where scheduled_at is null")
    result = run_alembic(env, "downgrade", "-1")
    assert result.returncode == 0, (result.stderr + result.stdout)[-2000:]
    assert run_psql(dsn, bin_dir, "select count(*) from pursuit_interviews") == "4"


def test_agent_credentials_arrive_empty_and_a_downgrade_keeps_a_stored_one(baseline_database):
    """The table starts empty and touches no row, so a receipt an assistant
    wrote before stays as it was for the retry that replays it; once an app
    holds a credential the downgrade stops rather than lose it."""
    env, dsn, bin_dir = baseline_database
    _seed(dsn, bin_dir)
    result = run_alembic(env, "upgrade", "f64528a1b69f")
    assert result.returncode == 0, (result.stderr + result.stdout)[-2000:]
    run_psql(dsn, bin_dir, "insert into command_receipts (workspace_id, principal_id, operation, idempotency_key,"
                           " input_hash, contract_version, result) values ('ws_" + "a" * 32 + "', 'agent',"
                           " 'pursuits.patch', 'retry-1', '" + "0" * 64 + "', '1.0', '{\"revision\": 2}')")
    receipt = "select principal_id, operation, idempotency_key, result::text from command_receipts"
    before = (_digest(dsn, bin_dir), run_psql(dsn, bin_dir, receipt))

    result = run_alembic(env, "upgrade", "b8e4d1f6a2c9")
    assert result.returncode == 0, (result.stderr + result.stdout)[-2000:]
    assert (_digest(dsn, bin_dir), run_psql(dsn, bin_dir, receipt)) == before
    assert run_psql(dsn, bin_dir, "select count(*) from agent_credentials") == "0"

    run_psql(dsn, bin_dir, "insert into agent_credentials (id, workspace_id, app, secret_hash, state, registered_at,"
                           " allowed_at) values ('" + "c" * 32 + "', 'ws_" + "a" * 32 + "', 'codex', '"
                           + "d" * 64 + "', 'active', now(), now())")
    result = run_alembic(env, "downgrade", "-1")
    assert result.returncode != 0
    assert "credentials would be lost" in result.stderr
    assert run_psql(dsn, bin_dir, "select count(*) from agent_credentials") == "1"
    assert run_psql(dsn, bin_dir, "select version_num from alembic_version") == "b8e4d1f6a2c9"

    run_psql(dsn, bin_dir, "delete from agent_credentials")
    result = run_alembic(env, "downgrade", "-1")
    assert result.returncode == 0, (result.stderr + result.stdout)[-2000:]
    assert run_psql(dsn, bin_dir, "select version_num from alembic_version") == "f64528a1b69f"
    assert (_digest(dsn, bin_dir), run_psql(dsn, bin_dir, receipt)) == before


def test_the_rehearsal_waits_for_its_opt_in_locally_and_always_runs_in_ci(
    monkeypatch, request
):
    """Closed, the fixture skips before it builds anything. Either the local flag
    or the integration flag CI sets opens it, so CI never skips a rehearsal."""

    monkeypatch.delenv(REHEARSAL_FLAG, raising=False)
    monkeypatch.delenv(skip_policy.ENV_FLAG, raising=False)
    assert not rehearsal_enabled()
    with pytest.raises(pytest.skip.Exception, match=REHEARSAL_FLAG):
        request.getfixturevalue("baseline_database")

    for opener in (REHEARSAL_FLAG, skip_policy.ENV_FLAG):
        with monkeypatch.context() as patched:
            patched.setenv(opener, "1")
            assert rehearsal_enabled(), opener
        assert not rehearsal_enabled()


def test_a_foreign_data_directory_is_refused(tmp_path):
    """The refusal fires, and says nothing was touched.

    The probe is faked rather than pointed at a real server: a control for "this
    would have hit the live cluster" must not go near the live cluster to prove it.
    """

    with pytest.raises(AssertionError) as caught:
        require_own_pgdata(str(Path.home() / ".roleband" / "db"), tmp_path / "rehearsal")
    assert "refusing to migrate" in str(caught.value)
    assert "Nothing has been migrated or seeded" in str(caught.value)


def test_a_symlinked_temp_path_is_accepted(tmp_path):
    """The macOS case the canonical comparison exists for.

    `/tmp` is a symlink to `/private/tmp`, so the server reports a path that is
    the same directory under a different name. Rejecting it would make the guard
    fire on every local run, and a guard that always fires gets deleted.
    """

    real = (tmp_path / "real").resolve()
    real.mkdir()
    link = tmp_path / "link"
    if sys.platform == "win32":
        # The same aliasing without the symlink privilege an ordinary Windows account lacks.
        import _winapi

        _winapi.CreateJunction(str(real), str(link))
    else:
        link.symlink_to(real)
    require_own_pgdata(str(real), link)  # must not raise


_OFFERS_REVISION = "d0b93054fb42"
_OFFERS_PARENT = "c71d0e5a9f38"
_KEPT_TERMS = {
    "company": "probeco", "listed": False, "base": 210000, "bonus_pct": 10, "vehicle": "rsu",
    "grant_unit": "shares", "grant": 4000, "strike": None, "price": None, "vesting": [25, 25, 25, 25],
    "sign_on": [30000, None],
}


def _keep_offer(dsn: str, bin_dir: Path, started_from: dict | None) -> dict:
    """The Stock tab's offer as the earlier schema keeps it: one settings row."""
    kept = {"inputs": _KEPT_TERMS, "answered": ["company", "base"], "started_from": started_from,
            "saved_at": "2026-11-10T09:30:00+00:00"}
    literal = json.dumps(kept).replace("'", "''")
    run_psql(dsn, bin_dir, f"insert into app_settings (key, value) values ('stock_offer', '{literal}'::jsonb)")
    return kept


def _kept_setting(dsn: str, bin_dir: Path) -> str:
    return run_psql(dsn, bin_dir, "select coalesce((select value::text from app_settings where key = 'stock_offer'), 'NONE')")


def test_the_kept_offer_moves_to_its_application_and_a_downgrade_refuses_to_lose_it(baseline_database):
    """The one offer the earlier schema kept was worked out from a role: it
    becomes that application's offer, and the schema it came from has nowhere
    to put an application's offer, so going back stops and keeps it."""
    env, dsn, bin_dir = baseline_database
    assert run_alembic(env, "upgrade", _OFFERS_PARENT).returncode == 0
    _seed(dsn, bin_dir)
    _keep_offer(dsn, bin_dir, {"company": "probeco", "title": "Staff Engineer"})

    result = run_alembic(env, "upgrade", _OFFERS_REVISION)
    assert result.returncode == 0, (result.stderr + result.stdout)[-2000:]
    moved = "select p.job_id, o.terms ->> 'base', o.revision, o.updated_at from pursuit_offers o join pursuits p on p.id = o.pursuit_id"
    assert run_psql(dsn, bin_dir, moved) == run_psql(
        dsn, bin_dir, "select id, '210000', 1, timestamptz '2026-11-10T09:30:00+00:00' from jobs")
    assert _kept_setting(dsn, bin_dir) == "NONE"
    # The migrated schema, with every later revision on it, is the one the
    # models describe; `alembic check` reads only the head.
    assert run_alembic(env, "upgrade", "head").returncode == 0
    check = run_alembic(env, "check")
    assert check.returncode == 0, (check.stderr + check.stdout)[-2000:]
    assert run_alembic(env, "downgrade", _OFFERS_REVISION).returncode == 0
    # A later write and the Stock tab's own offer both fit beside it.
    run_psql(dsn, bin_dir, "update pursuit_offers set notes = 'Ask for more', revision = nextval('pursuit_offer_revisions')")
    run_psql(dsn, bin_dir, "insert into pursuit_offers (terms) values ('{}'::jsonb)")
    rows = _rows(dsn, bin_dir, "pursuit_offers")

    result = run_alembic(env, "downgrade", "-1")

    assert result.returncode != 0
    assert "attached to applications" in result.stderr
    assert _rows(dsn, bin_dir, "pursuit_offers") == rows
    assert run_psql(dsn, bin_dir, _REVISION_QUERY) == _OFFERS_REVISION


def test_an_offer_from_no_one_role_stays_the_stock_tabs_through_an_upgrade_and_back(baseline_database):
    """An offer that names no role on the board stays unattached, the Stock
    tab's own; a downgrade puts it back where the earlier schema reads it."""
    env, dsn, bin_dir = baseline_database
    assert run_alembic(env, "upgrade", _OFFERS_PARENT).returncode == 0
    _seed(dsn, bin_dir)
    kept = _keep_offer(dsn, bin_dir, {"company": "elsewhere"})

    assert run_alembic(env, "upgrade", _OFFERS_REVISION).returncode == 0
    unattached = "select pursuit_id is null, terms = '{terms}'::jsonb, started_from ->> 'company' from pursuit_offers"
    assert run_psql(dsn, bin_dir, unattached.format(terms=json.dumps(_KEPT_TERMS))) == "t|t|elsewhere"

    result = run_alembic(env, "downgrade", "-1")
    assert result.returncode == 0, (result.stderr + result.stdout)[-2000:]
    assert run_psql(dsn, bin_dir, "select to_regclass('pursuit_offers') is null") == "t"
    back = json.loads(_kept_setting(dsn, bin_dir))
    assert {name: back[name] for name in ("inputs", "answered", "started_from")} == {
        name: kept[name] for name in ("inputs", "answered", "started_from")}
    assert datetime.fromisoformat(back["saved_at"]) == datetime.fromisoformat(kept["saved_at"])

    assert run_alembic(env, "upgrade", _OFFERS_REVISION).returncode == 0
    assert run_psql(dsn, bin_dir, unattached.format(terms=json.dumps(_KEPT_TERMS))) == "t|t|elsewhere"


_STAGED_REVISION = "333df79e2d8b"


def test_staged_estimates_land_beside_a_switch_under_way_and_going_back_restarts_it(baseline_database):
    """A switch under way when the staging table arrives keeps its cursor and
    report: the rows its batches already wrote are applied ones. Going back,
    the earlier code would resume from the cursor and find no rows for the jobs
    the batches staged, so the switch starts again from the first job, its
    report with it; the applied rows and the applied set stay as they were."""
    env, dsn, bin_dir = baseline_database
    assert run_alembic(env, "upgrade", f"{_STAGED_REVISION}-1").returncode == 0
    _seed(dsn, bin_dir)
    report = json.dumps({"jobs": 1, "moved": 1, "same": 0, "gained": 0, "lost": 0, "companies": {"probeco": 1}})
    run_psql(dsn, bin_dir, f"""
        insert into reference_state (id, applied_fp, target_fp, target_report, cursor_job_id)
          select 1, 'applied', 'target', '{report}'::jsonb, max(id) from jobs;
        insert into job_comp_estimate (job_id, source, comp_median, comp_currency, sources, ref_fp)
          select id, 'roleband', 300000, 'USD', '[]'::jsonb, 'old' from jobs;
    """)
    state = "select applied_fp, target_fp, cursor_job_id = (select max(id) from jobs), target_report ->> 'jobs' " \
            "from reference_state"
    assert run_psql(dsn, bin_dir, state) == "applied|target|t|1"

    result = run_alembic(env, "upgrade", "head")
    assert result.returncode == 0, (result.stderr + result.stdout)[-2000:]
    assert run_psql(dsn, bin_dir, state) == "applied|target|t|1"
    run_psql(dsn, bin_dir, """
        insert into job_comp_estimate_staged (job_id, source, target_fp, comp_median, comp_currency, sources, ref_fp)
          select id, 'roleband', 'target', 330000, 'USD', '[]'::jsonb, 'new' from jobs;
    """)
    check = run_alembic(env, "check")
    assert check.returncode == 0, (check.stderr + check.stdout)[-2000:]

    # Named, not "-1": a later head would be the one step down.
    result = run_alembic(env, "downgrade", f"{_STAGED_REVISION}-1")
    assert result.returncode == 0, (result.stderr + result.stdout)[-2000:]
    assert run_psql(dsn, bin_dir, "select applied_fp, target_fp, cursor_job_id, target_report ->> 'jobs' "
                                  "from reference_state") == "applied|target|0|0"
    assert run_psql(dsn, bin_dir, "select to_regclass('job_comp_estimate_staged') is null") == "t"
    assert run_psql(dsn, bin_dir, "select comp_median, ref_fp from job_comp_estimate") == "300000|old"
    assert run_alembic(env, "upgrade", "head").returncode == 0


@pytest.mark.skipif(sys.platform == "win32", reason="on Windows the checkpoint takes the dump's place (test_windows_migration.py)")
def test_an_install_with_no_posting_yet_is_backed_up_and_takes_an_update_that_migrates(baseline_database, tmp_path):
    """The Mac app before its first scan that finds anything: a backup at first start, one each
    night, then an update whose engine is ahead of the database."""
    env, dsn, bin_dir = baseline_database
    state = tmp_path / "state"
    env = {**env, "ROLEBAND_STATE_DIR": str(state)}
    assert run_psql(dsn, bin_dir, "select count(*) from jobs") == "0"
    run_psql(dsn, bin_dir, "insert into app_settings (key, value) values ('kept', '1'::jsonb)")

    def run(*args: str) -> None:
        done = subprocess.run([sys.executable, *args], cwd=Path(__file__).resolve().parents[1], env=env,
                              capture_output=True, text=True)
        assert done.returncode == 0, (done.stderr + done.stdout)[-2000:]

    for _night in range(2):
        run("-m", "tracker.supervisor.entries", "backup")
    assert len(list((state / "backups").glob("*.dump"))) == 2

    run("-c", "from tracker.supervisor.prepare import migrate; migrate()")
    assert run_psql(dsn, bin_dir, "select version_num from alembic_version") not in ("", BASELINE_REVISION)
    assert run_psql(dsn, bin_dir, "select count(*) from app_settings where key = 'kept'") == "1"
    newest = max((state / "backups").glob("*.dump"))
    revision = subprocess.run([str(bin_dir / "pg_restore"), "--data-only", "--table=alembic_version", "--file=-", str(newest)],
                              check=True, capture_output=True, text=True).stdout
    assert BASELINE_REVISION in revision, "the last dump is the database as it was before the migration"
