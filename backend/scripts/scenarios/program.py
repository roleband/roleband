"""The part of `scripts.scenario_workspace` that runs inside the workspace's own environment.

Never run by hand: the command starts it with the settings that point it at the
workspace, and it refuses any other database.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

import httpx
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from scripts.scenarios.environment import (
    BACKEND,
    DASHBOARD_PORT,
    DATABASE,
    MARKER,
    NotAWorkspace,
    ignore_env_file,
    read_marker,
    write_marker,
)

ignore_env_file()

from scripts.scenarios.person import Person  # noqa: E402 - the models read a setting as they load
from tracker.config import get_settings  # noqa: E402


def _home() -> Path:
    """The workspace's folder, proved by what the settings resolve to."""
    settings = get_settings()
    home = Path(settings.db_pgdata or "").parent
    if settings.database_url_override or not settings.db_embedded or settings.postgres_db != DATABASE or not (home / MARKER).is_file():
        raise NotAWorkspace("This is not a scenario workspace's database. Use `python -m scripts.scenario_workspace`.")
    return home


async def _empty_database() -> None:
    url = make_url(get_settings().database_url)
    if url.database != DATABASE:
        raise NotAWorkspace(f"refusing to replace the database {url.database!r}")
    admin = create_async_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    async with admin.connect() as connection:
        await connection.execute(text(f'DROP DATABASE IF EXISTS "{DATABASE}" WITH (FORCE)'))
        await connection.execute(text(f'CREATE DATABASE "{DATABASE}"'))
    await admin.dispose()


def _connect_the_assistant(home: Path) -> None:
    """The files `roleband connect` leaves in Claude Code's folder, in the workspace's
    own copy of that folder, so its screens show an assistant that is connected."""
    from tracker.platform import agent_hosts as hosts

    folder = hosts.claude_dir()
    if not folder.is_relative_to(home):
        raise NotAWorkspace(f"{folder} is not the workspace's own assistant folder")
    for skill in hosts.SKILLS:
        into = hosts.skill_dir("claude-code", skill)
        plans = hosts.plan_skill(skill, into, None)
        for file in plans:
            file.path.parent.mkdir(parents=True, exist_ok=True)
            file.path.write_bytes(file.content)
        record = hosts.Record(skill.version, {file.name: hosts.sha256(file.content) for file in plans})
        (into / hosts.SKILL_RECORD).write_text(record.as_json(), encoding="utf-8")
    (folder / "settings.json").write_text(json.dumps({
        "sandbox": {"excludedCommands": [hosts.CLAUDE_EXCLUDED]}, "permissions": {"allow": list(hosts.claude_rules())},
    }), encoding="utf-8")


def _client() -> httpx.AsyncClient:
    from scripts.scenarios.served import app

    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8010", timeout=60)


async def _build(home: Path) -> None:
    from alembic.config import Config

    from alembic import command
    from scripts.scenarios import boards, walkthrough
    from scripts.scenarios.build import build
    from tracker.db.session import get_engine

    started = time.monotonic()
    await _empty_database()
    _connect_the_assistant(home)
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    # Alembic names every migration it applies; on an empty database that is all of them.
    logging.disable(logging.INFO)
    await asyncio.to_thread(command.upgrade, config, "head")
    logging.disable(logging.NOTSET)
    settings = get_settings()
    model = None
    if boards.model_ready(settings):
        model = boards.remember_vectors(home / "cache" / "scenario-vectors.json")
    else:
        boards.use_hashed_words(settings)
    try:
        async with _client() as api:
            made = await build(api, get_engine(), settings,
                               say=lambda line: print(f"  {time.monotonic() - started:4.0f} s  {line}", flush=True))
            await walkthrough.write(made.person, home / "walkthrough", f"http://localhost:{DASHBOARD_PORT}")
    finally:
        await get_engine().dispose()
        if model is not None:
            model.keep()
    write_marker(home, {"built_on": made.clock.today.isoformat(), "built_at": made.clock.now.isoformat()})
    print(f"Built in {time.monotonic() - started:.0f} s.")


async def _check(home: Path) -> int:
    from scripts.scenarios.checks import check, report

    async with _person(home) as person:
        results = await check(person)
    print(report(results))
    return 1 if any(one.fails for one in results) else 0


async def _list(home: Path, port: int) -> None:
    from scripts.scenarios.catalogue import SCENARIOS
    from scripts.scenarios.checks import address

    async with _person(home) as person:
        for one in SCENARIOS:
            print(f"{one.area}: {one.title}\n  http://localhost:{port}{await address(person, one)}\n  {one.shows}"
                  + (f"\n  Known gap: {one.gap}" if one.gap else ""))


@asynccontextmanager
async def _person(home: Path) -> AsyncIterator[Person]:
    """The person of a workspace that is already built."""
    from scripts.scenarios.clock import StoryClock
    from tracker.db.session import get_engine
    from tracker.platform.local_zone import local_zone

    engine = get_engine()
    clock = StoryClock(engine, datetime.fromisoformat(read_marker(home)["built_at"]), local_zone())
    async with _client() as api:
        yield Person(api, async_sessionmaker(engine, expire_on_commit=False), clock)
    await engine.dispose()


def _stop_database(pgdata: Path) -> None:
    from pixeltable_pgserver.postgres_server import PostmasterInfo

    from tracker.platform.embedded_db import stop_server

    # The server outlives the command, so a crash or a restart leaves its lock file,
    # and the process number in it can be another program's by now.
    server = PostmasterInfo.read_from_pgdata(pgdata)
    if server is not None and server.is_running():
        stop_server(pgdata)


def main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

    what = argv[1]
    if what == "build":
        asyncio.run(_build(_home()))
        return 0
    if what == "check":
        return asyncio.run(_check(_home()))
    if what == "list":
        asyncio.run(_list(_home(), int(argv[2])))
        return 0
    if what == "stop":
        _stop_database(_home() / "pg")
        return 0
    raise SystemExit(f"unknown: {what}")


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv))
    except NotAWorkspace as refused:
        print(refused, file=sys.stderr)
        raise SystemExit(1) from None
