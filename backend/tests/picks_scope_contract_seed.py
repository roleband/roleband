"""Open roles and a Board for the top picks scope and preflight contract.

`seed_roles` saves the Board of a real setup run (director+ and principal,
product and program management, Silicon Valley) through the Settings route,
which projects each role's `in_scope` as the Board does, beside open roles the
person said they would take and the Board hides (a senior role, an
engineering manager, a role in New York). The helpers call the agent routes
the way the CLI does.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select

from tests.factories import make_company, make_job
from tracker.agents.config import AgentAccessConfig, set_agent_access
from tracker.agents.operations.workspace import ensure_workspace_id
from tracker.api.agent_operations import IDEMPOTENCY_KEY_HEADER, PREFIX
from tracker.db.models import Job

HOST = {"X-RoleBand-Host": "claude-code"}
_keys = iter(range(10_000))

#: The Board of the setup run: what the person browses.
BOARD = {
    "enabled_role_groups": ["product_management", "program_management"],
    "enabled_role_tracks": ["product_program"],
    "enabled_seniority_bands": ["principal", "director_plus"],
    "enabled_location_groups": ["silicon_valley"],
}


def new_key() -> str:
    return f"idk_scope_{next(_keys):06d}"


async def agent_read(api_client, path: str, **params: Any):
    response = await api_client.get(f"{PREFIX}{path}", params=params, headers=HOST)
    return response, response.json()


async def agent_write(api_client, method: str, path: str, body: dict[str, Any], *, key: str | None = None):
    response = await api_client.request(
        method, f"{PREFIX}{path}", json=body, headers={IDEMPOTENCY_KEY_HEADER: key or new_key(), **HOST},
    )
    return response, response.json()


def ok_data(response, body: dict) -> dict:
    assert response.status_code == 200 and body["ok"] is True, body
    return body["data"]


async def patch_scope(api_client, *, key: str | None = None, **body: Any):
    return await agent_write(api_client, "PATCH", "/picks/scope", body, key=key)


async def seed_roles(api_client, db_session) -> dict[str, int]:
    """Open roles at two followed companies, and the Board of the setup run
    saved through the Settings screen's route, which projects each role's
    `in_scope` as the Board does."""
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=True))
    await ensure_workspace_id(db_session)
    now = datetime.now(UTC)
    seen = now - timedelta(hours=5)
    db_session.add_all([make_company("google", "Google"), make_company("stripe", "Stripe")])
    rows = {
        "director": make_job("director", title="Director of Product, Ads", level_band="director_plus"),
        "principal": make_job("principal", company="stripe", title="Principal Product Manager", level_band="principal"),
        "unstated": make_job(
            "unstated", company="stripe", title="Product Manager, Risk", level_band="mid", level_basis="none",
        ),
        "remote": make_job(
            "remote", title="Director of Product, Cloud", level_band="director_plus", workplace_type="remote",
        ),
        # The roles the person said they would take, which the Board hides.
        "senior": make_job("senior", title="Senior Product Manager, Pricing", level_band="senior"),
        "manager": make_job(
            "manager", company="stripe", title="Director of Engineering, Payments", level_band="director_plus",
            family="engineering_management", track="management",
        ),
        "new_york": make_job(
            "new_york", title="Director of Product, Maps", level_band="director_plus",
            locations=["New York, NY, USA"], location_groups=["new_york"],
        ),
    }
    for job in rows.values():
        job.first_seen, job.last_seen = seen, now
    db_session.add_all(rows.values())
    await db_session.commit()
    saved = await api_client.put("/api/settings", json=BOARD)
    assert saved.status_code == 200, saved.text
    jobs = {name: job.id for name, job in rows.items()}
    db_session.expire_all()
    on_board = set((await db_session.scalars(select(Job.id).where(Job.in_scope.is_(True)))).all())
    assert on_board == {jobs[name] for name in ("director", "principal", "unstated", "remote")}
    return jobs
