"""The person's assistant, acting through the routes the `roleband` command calls.

It connects as Claude Code with a credential of its own, reads, writes, is
refused once, and chooses Top picks in five daily runs. Everything Settings and
Activity show about it is what those routes recorded.
"""

from __future__ import annotations

import base64
import hashlib
from typing import Any

import httpx

from scripts.scenarios.documents import File
from scripts.scenarios.person import Person, When
from tracker.api.agent_operations import (
    CREDENTIAL_HEADER,
    IDEMPOTENCY_KEY_HEADER,
    PREFIX,
)

#: The brief: what the person told their assistant they want.
BRIEF: dict[str, Any] = {
    "urgency": "active",
    "baseline": {"title": "Staff Software Engineer", "level": "staff", "employer": "Northwind Ledger", "pay": 236000,
                 "place": "San Francisco, CA", "work_mode": "hybrid", "keep": ["Real ownership of a core system"],
                 "missing": ["A product people talk about"]},
    "rules": [{"text": "Base of 200,000 dollars or more", "check": {"form": "min_base", "amount": 200000}},
              {"text": "Staff level or above", "check": {"form": "min_level", "level": "staff"}},
              {"text": "Nothing that needs a security clearance"}],
    "pulls": [{"text": "Owns a system others build on", "weight": 3}, {"text": "Writing tools or payments", "weight": 2},
              {"text": "Small enough to know everyone", "weight": 1}],
    "tradeoffs": [{"text": "Scope over pay once pay matches today"}],
    "targets": {"companies": ["Quillfern", "Tarnwick Pay"], "kinds": ["Staff engineer", "Engineering manager"],
                "avoid": ["Advertising"]},
    "budget": {"count": 3, "per": "week"},
}

#: Why each pick was picked, by posting. The rest of a batch passes or nearly does.
PICKS: dict[str, tuple[tuple[str, str, str], ...]] = {
    "text-long": (("Owns the document model", " every other team at Quillfern builds on.", "p1"),
                  ("270,000 to 330,000 base", ", above the 236,000 you hold.", "baseline")),
    "place-many": (("A platform for every engineer", " at a payments company you named.", "p1"),
                   ("232,000 to 288,000 base", ", around what you hold, for a wider remit.", "baseline")),
    "related-core": (("Writing tools", ", and the collaboration core rather than a feature on top.", "p2"),
                     ("262,000 to 318,000 base", ", a clear step up.", "baseline")),
    "level-principal": (("The ledger itself", ", which is the work you said you would miss.", "p1"),
                        ("Payments", ", one of the two fields you named.", "p2")),
}
NEAR: dict[str, tuple[str, str, str]] = {
    "text-short": ("Staff, and small enough to know everyone", ", but the base starts under your floor.", "r1"),
    "place-unstated-mode": ("Owns telemetry others depend on", ", but the contract asks for a clearance.", "r3"),
}


#: What it noted on the CV for Osprelle: quotes are the posting's own words and
#: the CV's, which the app looks for in both.
CV_NOTES: dict[str, Any] = {
    "open": [
        {"question": "Did you hire any of the nine engineers at Northwind, or build a team before that?",
         "why": "They ask for one team built from scratch, and the CV does not say."},
        {"question": "Have you given someone a hard review, and what came of it?",
         "why": "It is one of their five requirements."},
    ],
    "told": ["The ledger split took three quarters, with finance and support in the room each week."],
    "points": [
        {"asks": "A technical background deep enough to challenge an architecture and be thanked for it", "standing": "strong",
         "lines": [{"text": "Cut the 99th percentile of the posting path from 840 ms to 210 ms by batching fsyncs and moving "
                            "fee lookups out of the transaction.", "place": "Northwind Ledger"}]},
        {"asks": "Background in payments, logistics or another domain where mistakes cost money the same day",
         "standing": "strong",
         "lines": [{"text": "with no reconciliation break across 31 daily closes", "place": "Northwind Ledger"},
                   {"text": "Owned the event pipeline behind delivery estimates: 4 billion events a day, 12 consumers.",
                    "place": "Contoso Courier"}]},
        {"asks": "Run an on-call rota that a parent of small children would accept.", "standing": "strong",
         "lines": [{"text": "Took over the on-call rota at eight engineers and brought pages per week from 41 to 6.",
                    "place": "Fabrikam Atlas"}]},
        {"asks": "4+ years managing software engineers, including at least one team you built from scratch",
         "standing": "thin", "note": "Leads a team; no years and no hiring.",
         "lines": [{"text": "Led nine engineers through the move from a single ledger to regional ledgers",
                    "place": "Northwind Ledger"}]},
        {"asks": "Comfort with ambiguity, and the habit of writing down what you decided and why", "standing": "thin",
         "note": "Shows the writing, not the deciding.",
         "lines": [{"text": "Wrote the incident review format the company now uses", "place": "Northwind Ledger"}]},
        {"asks": "Experience with performance conversations at both ends of the range", "standing": "missing",
         "note": "Nothing on reviews or promotions."},
        {"asks": "Experience managing managers", "standing": "missing", "note": "You said you have not done this yet."},
    ],
    "score": 60,
    "usual_score": 45,
}


class Assistant:
    def __init__(self, person: Person) -> None:
        self.person = person
        self._id = hashlib.md5(b"scenario assistant", usedforsecurity=False).hexdigest()
        self._secret = hashlib.sha256(b"scenario assistant").hexdigest()
        self._calls = 0

    async def _ask(self, method: str, path: str, body: Any = None, *, host: str = "claude-code") -> httpx.Response:
        self._calls += 1
        headers = {"X-RoleBand-Host": host}
        if host == "claude-code":
            headers[CREDENTIAL_HEADER] = f"{self._id}.{self._secret}"
        if method != "GET":
            headers[IDEMPOTENCY_KEY_HEADER] = f"idk_scenario_{self._calls:05d}"
        query = body if method == "GET" else None
        return await self.person.api.request(
            method, PREFIX + path, params=query, json=None if method == "GET" else body, headers=headers,
        )

    async def do(self, method: str, path: str, body: Any = None) -> Any:
        answer = await self._ask(method, path, body)
        said = answer.json()
        if not said.get("ok"):
            raise RuntimeError(f"assistant {method} {path}: {said}")
        return said["data"]

    # ---- connecting ---------------------------------------------------------- #

    async def connect(self) -> None:
        call = self.person.call
        await call("PUT", "/api/intelligence/agents", {"enabled": True, "allow_writes": True})
        await call("POST", "/api/agent/credentials", {
            "app": "claude-code", "id": self._id, "secret_sha256": hashlib.sha256(self._secret.encode()).hexdigest(),
        })
        await self.do("GET", "/status")

    async def second_app_waits(self) -> None:
        """Codex connects, and connects again from another machine: the second
        credential waits for the person's yes."""
        for made in (b"codex", b"codex again"):
            await self.person.call("POST", "/api/agent/credentials", {
                "app": "codex", "id": hashlib.md5(made, usedforsecurity=False).hexdigest(),
                "secret_sha256": hashlib.sha256(made).hexdigest(),
            })

    # ---- everyday work --------------------------------------------------------- #

    async def looks_around(self) -> None:
        await self.do("GET", "/radar/summary")
        await self.do("GET", "/opportunities", {"query": "staff engineer", "limit": 5})
        await self.do("GET", "/applications")
        await self.do("GET", "/insights/overview")

    async def reads_role(self, key: str) -> None:
        job = await self.person.job(key)
        await self.do("GET", f"/opportunities/{job}", {"view": "detail"})
        await self.do("GET", f"/pursuits/{job}")

    async def moves(self, key: str, stage: str, notes: str | None = None) -> None:
        job = await self.person.job(key)
        held = await self.do("GET", f"/pursuits/{job}")
        await self.do("PATCH", f"/pursuits/{job}",
                      {"if_revision": _revision(held), "stage": stage, **({"notes": notes} if notes else {})})

    async def adds_step(self, key: str, words: str, due: When) -> None:
        job = await self.person.job(key)
        held = await self.do("GET", f"/pursuits/{job}")
        await self.do("POST", f"/pursuits/{job}/steps",
                      {"if_revision": _revision(held), "text": words, "due": self.person.moment_of(due).isoformat()})

    async def drafts_cv(self, key: str, cv: File, *, notes: dict[str, Any] | None = None) -> None:
        """A CV made for the role, which waits for the person to choose it, and what it noted on it."""
        job = await self.person.job(key)
        draft = await self.do("POST", f"/pursuits/{job}/documents/cv-draft", {
            "filename": cv.name, "content_base64": base64.b64encode(cv.content).decode(),
        })
        if notes:
            held = await self.do("GET", f"/pursuits/{job}/cv-notes")
            await self.do("PUT", f"/pursuits/{job}/cv-notes",
                          {"if_revision": held["revision"], "document_id": draft["document_id"], **notes})

    async def from_mail(self, key: str, kind: str, message: str, reason: str, *, label: str | None = None,
                        when: When | None = None, form: str | None = None, link: str | None = None,
                        of: str | None = None) -> None:
        """A recruiter's mail it read asks for a round, a new time, or none."""
        moment = self.person.moment_of(when).isoformat() if when else None
        body: dict[str, Any] = {"kind": kind, "message_id": message, "reason": reason}
        if of:
            body["interview_id"] = await self.person.round_id(key, of)
        if kind == "round_add":
            body["round"] = {"label": label, "scheduled_at": moment, "format": form, "link": link}
        if kind == "round_date":
            body["date"] = {"scheduled_at": moment}
        await self.do("POST", f"/pursuits/{await self.person.job(key)}/proposals", body)

    async def is_refused(self) -> None:
        """It may not follow companies, and tries."""
        await self.person.call("PATCH", "/api/intelligence/agents", {"groups": {"controlling_collection": "off"}})
        answer = await self._ask("POST", "/companies/ardenfold/unfollow", {})
        if answer.json().get("ok"):
            raise RuntimeError("the assistant followed a company its person switched off")

    # ---- Top picks ---------------------------------------------------------------- #

    async def sets_up_picks(self, cv: File) -> None:
        added = await self.do("POST", "/background/documents", {
            "filename": cv.name, "content_base64": base64.b64encode(cv.content).decode(),
        })
        await self.do("PUT", "/background", {
            "reading": {"current": {"title": "Staff Software Engineer", "employer": "Northwind Ledger", "since": "2021"},
                        "years": 11, "strengths": ["Ledgers and money movement", "Migrations that finish"]},
            "source": "document", "document_id": added["document"]["id"], "confirmed": True,
        })
        await self.do("PATCH", "/brief", {
            "if_revision": 0, "reason": "What the person said in setup.", "activate": True,
            "summary": "Active search. Staff or above, owning a system others build on.", **BRIEF,
        })
        await self.do("PUT", "/picks/mode",
                      {"state": "on", "routine_host": "claude-code", "schedule": "daily 09:30", "daily_cap": 1000})

    async def chooses(self, *, stop_early: bool = False) -> None:
        """One daily run: every role handed out gets a verdict and a reason."""
        run = await self.do("POST", "/picks/runs", {"model": "claude-opus-5-6"})
        batch, cursor, picked = list(run["batch"]), run["next_cursor"], {await self._id_or_none(key): key for key in PICKS}
        near = {await self._id_or_none(key): key for key in NEAR}
        while cursor is not None and not stop_early:
            more = await self.do("POST", "/picks/runs/next", {"run": run["run"], "cursor": cursor})
            batch, cursor = batch + more["batch"], more["next_cursor"]
        verdicts = []
        for number, role in enumerate(batch):
            job = role["job"]
            if job in picked:
                verdicts.append({"job": job, "verdict": "pick", "against_baseline": "better", "reasons": [
                    {"opening": opening, "rest": rest, "brief_item": item} for opening, rest, item in PICKS[picked[job]]]})
            elif job in near:
                opening, rest, item = NEAR[near[job]]
                verdicts.append({"job": job, "verdict": "near_miss", "against_baseline": "comparable",
                                 "reasons": [{"opening": opening, "rest": rest, "brief_item": item}]})
            else:
                code, note = _PASSES[number % len(_PASSES)]
                verdicts.append({"job": job, "verdict": "pass", "pass_code": code, "note": note})
        for at in range(0, len(verdicts), 20):
            decided = await self.do("POST", "/picks/verdicts", {
                "run": run["run"], "brief_version": run["brief"]["version"], "verdicts": verdicts[at:at + 20]})
            if refused := [one for one in decided["results"] if one["outcome"] == "refused"]:
                raise RuntimeError(f"the app refused verdicts: {refused}")
        await self.do("POST", "/picks/runs/finish", {
            "run": run["run"], "tokens": 2400 * max(1, len(batch)),
            **({"outcome": "stopped", "note": "The person closed the session."} if stop_early else {"outcome": "finished"}),
        })

    async def _id_or_none(self, key: str) -> int | None:
        try:
            return await self.person.job(key)
        except LookupError:
            return None


_PASSES: tuple[tuple[str, str], ...] = (
    ("not_better", "Same scope as today for the same pay."),
    ("off_direction", "A feature team, not a system others build on."),
)


def _revision(answer: dict[str, Any]) -> int:
    return int(answer["revision"] if "revision" in answer else answer["pursuit"]["revision"])
