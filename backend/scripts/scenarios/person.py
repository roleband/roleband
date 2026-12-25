"""What the person does, through the routes their dashboard calls.

Each method is one act: a star, a move, a file attached. The request runs
against the app in this process, so the app validates it, writes its history and
decides its consequences, and a route that changes its contract breaks the
workspace here rather than on a screen. The person's assistant acts through its
own routes (`scripts.scenarios.assistant`); only a calendar has none.
"""

from __future__ import annotations

import base64
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import select

from scripts.scenarios.boards import Sessions
from scripts.scenarios.clock import StoryClock
from scripts.scenarios.documents import File
from scripts.scenarios.postings import BY_KEY
from tracker.agents.proposals import ProposalWrite, propose
from tracker.db.models import Job


@dataclass(frozen=True)
class When:
    """A moment named by its day: `hour` None is the day itself, with no time."""

    day: float
    hour: int | None = None
    minute: int = 0


class Person:
    def __init__(self, api: httpx.AsyncClient, sessions: Sessions, clock: StoryClock) -> None:
        self.api, self.sessions, self.clock = api, sessions, clock
        self._ids: dict[str, int] = {}

    async def job(self, key: str) -> int:
        if key not in self._ids:
            async with self.sessions() as session:
                found = await session.scalar(select(Job.id).where(Job.req_id == BY_KEY[key].req_id))
            if found is None:
                raise LookupError(f"no scan has read {key!r} yet: its story starts before its posting does")
            self._ids[key] = found
        return self._ids[key]

    async def call(self, method: str, path: str, body: Any = None) -> Any:
        answer = await self.api.request(method, path, json=body)
        if answer.is_error:
            raise RuntimeError(f"{method} {path} answered {answer.status_code}: {answer.text[:600]}")
        return answer.json() if answer.content else None

    def moment_of(self, when: When | datetime) -> datetime:
        if isinstance(when, datetime):
            return when
        if when.hour is None:
            return self.clock.end_of(int(when.day))
        return self.clock.on(when.day, when.hour, when.minute)

    # ---- the radar --------------------------------------------------------- #

    async def star(self, key: str) -> None:
        await self.call("PUT", f"/api/jobs/{await self.job(key)}/favorite")

    async def read(self, key: str) -> None:
        await self.call("POST", f"/api/jobs/{await self.job(key)}/view")

    async def hide(self, key: str, reason: str, words: str | None = None) -> None:
        await self.call("PUT", f"/api/jobs/{await self.job(key)}/feedback",
                        {"verdict": "dismissed", "reason": reason, "reason_text": words})

    async def compares(self, scope: str, keys: list[str]) -> None:
        await self.call("PUT", f"/api/compare-selection?scope={scope}", {"job_ids": [await self.job(key) for key in keys]})

    async def says_related(self, key: str) -> None:
        """The duplicate question answered: two openings of one kind, not one listed twice."""
        waiting = (await self.call("GET", "/api/lineage/review?limit=50"))["items"]
        job = await self.job(key)
        link = next(one["link"]["id"] for one in waiting if one["link"]["job_id"] == job)
        await self.call("POST", f"/api/lineage/links/{link}/review", {"verdict": "twin"})

    async def keeps_usage_private(self) -> None:
        """The first-run question about usage figures, answered no."""
        groups = (await self.call("GET", "/api/usage"))["groups"]
        await self.call("PUT", "/api/usage/consent", {
            "answers": {one["group"]: False for one in groups}, "text": "No thanks", "locale": "en",
            "fingerprints": {one["group"]: one["fingerprint"] for one in groups},
        })

    async def catches_up(self, day: float) -> None:
        """Every notification from before a day is read, and the oldest cleared away."""
        listed = (await self.call("GET", "/api/notifications?limit=100"))["items"]
        older = [one for one in listed if datetime.fromisoformat(one["created_at"]) < self.clock.on(day)]
        for one in older:
            await self.call("POST", f"/api/notifications/{one['id']}/read")
        for one in older[-1:]:
            await self.call("POST", f"/api/notifications/{one['id']}/dismiss")

    # ---- the pipeline ------------------------------------------------------- #

    async def move(self, key: str, stage: str, **fields: Any) -> None:
        await self.call("PUT", f"/api/jobs/{await self.job(key)}/pursuit", {"stage": stage, **fields})

    async def rank(self, key: str, priority: int) -> None:
        await self.call("PUT", f"/api/jobs/{await self.job(key)}/pursuit", {"priority": priority})

    async def note(self, key: str, words: str) -> None:
        await self.call("PUT", f"/api/jobs/{await self.job(key)}/pursuit", {"notes": words})

    async def remove(self, key: str) -> None:
        await self.call("DELETE", f"/api/jobs/{await self.job(key)}/favorite")

    async def comment(self, key: str, words: str, *, then: str | None = None) -> None:
        """A comment; `then` is what the person edited it to a moment later."""
        job = await self.job(key)
        made = await self.call("POST", f"/api/jobs/{job}/pursuit/comments", {"body": words})
        if then is not None:
            await self.call("PUT", f"/api/jobs/{job}/pursuit/comments/{made['comment']['id']}", {"body": then})

    async def step(self, key: str, words: str, due: When | None = None, *, done: bool = False) -> None:
        job = await self.job(key)
        made = await self.call("POST", f"/api/jobs/{job}/pursuit/steps",
                               {"text": words, "due": self.moment_of(due).isoformat() if due else None})
        if done:
            await self.call("PATCH", f"/api/jobs/{job}/pursuit/steps/{made['step']['id']}", {"done": True})

    async def attach(self, key: str, kind: str, file: File) -> None:
        """A file for the role, in place of the draft of its kind if there is one."""
        job = await self.job(key)
        held = (await self.call("GET", f"/api/applications/{job}"))["documents"]["drafts"]
        draft = next((doc["id"] for doc in held if doc["kind"] == kind), None)
        await self.call("POST", f"/api/jobs/{job}/pursuit/documents", {
            "kind": kind, "filename": file.name, "content_base64": base64.b64encode(file.content).decode(),
            "replaces": draft,
        })

    async def send(self, key: str) -> None:
        await self.call("POST", f"/api/jobs/{await self.job(key)}/pursuit/submissions")

    async def round(
        self, key: str, label: str, when: When | datetime | None = None, *, form: str | None = None,
        link: str | None = None, notes: str | None = None, outcome: str | None = None,
        prepared: list[str] | None = None,
    ) -> None:
        """An interview. A `When` with no hour is a day the time is not known for."""
        all_day = isinstance(when, When) and when.hour is None
        moment = None if when is None else self.clock.on(when.day, 0) if all_day and isinstance(when, When) else self.moment_of(when)
        await self.call("POST", f"/api/jobs/{await self.job(key)}/pursuit/interviews", {
            "label": label, "scheduled_at": moment.isoformat() if moment else None, "all_day": all_day, "format": form,
            "link": link, "notes": notes, "outcome": outcome, "prepared": prepared,
        })

    async def how_it_went(self, key: str, label: str, outcome: str, notes: str | None = None) -> None:
        await self.call("PATCH", f"/api/jobs/{await self.job(key)}/pursuit/interviews/{await self.round_id(key, label)}",
                        {"outcome": outcome, **({"notes": notes} if notes else {})})

    async def offer(self, key: str, *, currency: str = "USD", start: int | None = None, expires: float | None = None,
                    notes: str | None = None, **terms: Any) -> None:
        """An offer's terms; anything not given is blank, as the form leaves it."""
        blank = {"company": BY_KEY[key].company_slug, "listed": True, "base": None, "bonus_pct": None, "vehicle": "rsu",
                 "grant_unit": "dollars", "grant": None, "strike": None, "price": None, "vesting": None,
                 "sign_on": [None, None]}
        await self.call("PUT", f"/api/jobs/{await self.job(key)}/pursuit/offer", {
            "revision": 0, "terms": {**blank, **terms}, "currency": currency,
            "start_date": (self.clock.today + timedelta(days=start)).isoformat() if start is not None else None,
            "expires_at": self.clock.end_of(int(expires)).isoformat() if expires is not None else None, "notes": notes,
        })

    # ---- their calendar ----------------------------------------------------- #

    async def invited(self, key: str, kind: str, ref: str, *, label: str | None = None, when: When | None = None,
                      form: str | None = None, link: str | None = None, of: str | None = None) -> None:
        """A calendar invite that names a round, waiting for the person's yes.
        Calendars are read on the person's machine, never through a route."""
        job = await self.job(key)
        moment = self.moment_of(when) if when else None
        write = ProposalWrite.model_validate({
            "kind": kind, "interview_id": await self.round_id(key, of) if of else None, "source_ref": ref,
            "round": {"label": label, "scheduled_at": moment, "format": form, "link": link} if kind == "round_add" else None,
            "date": {"scheduled_at": moment} if kind == "round_date" else None,
        })
        async with self.sessions() as session:
            await propose(session, job, write, actor="calendar", source="calendar")
            await session.commit()

    async def round_id(self, key: str, label: str) -> int:
        rounds = (await self.call("GET", f"/api/applications/{await self.job(key)}"))["interviews"]
        return next(one["id"] for one in rounds if one["label"] == label)

    async def answers_proposal(self, key: str, *, accept: bool) -> None:
        job = await self.job(key)
        waiting = (await self.call("GET", f"/api/applications/{job}"))["proposals"]
        await self.call("POST", f"/api/jobs/{job}/pursuit/proposals/{waiting[0]['id']}/{'accept' if accept else 'dismiss'}")


Act = Callable[..., Awaitable[None]]


@dataclass(frozen=True)
class Beat:
    day: float
    hour: int
    minute: int
    #: The order it was written in, for beats of one minute.
    order: int
    act: Act
    args: tuple[Any, ...]
    kwargs: dict[str, Any] = field(default_factory=dict)


class Story:
    """The beats of one role, or of the screens around the roles."""

    def __init__(self, book: list[Beat], key: str | None = None) -> None:
        self._book, self._key = book, key

    def on(self, day: float, hour: int, act: Act, *args: Any, minute: int = 0, **kwargs: Any) -> Story:
        named = args if self._key is None else (self._key, *args)
        self._book.append(Beat(day, hour, minute, len(self._book), act, named, kwargs))
        return self
