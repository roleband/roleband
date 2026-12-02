"""Following and unfollowing companies: the one transaction behind every caller.

The Companies screen (`PUT /api/companies/selection`) and an assistant's
`companies.follow` and `companies.unfollow` change the roster through
`apply_selection`, so a company is followed the same way whoever asks: a
company not tracked yet becomes a row with its profile, an agreement given for
a walled or user-directed company is recorded before the follow it unlocks, and
a follow that needs one and has none is refused before anything changes.

Nothing here commits: the caller owns the transaction, and after the commit it
asks for the first scans (`tracker.api.follow_scans`).
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from tracker.company_store import (
    CompanyError,
    add_company,
    record_consent,
    require_consent_to_follow,
    resolve_company,
)
from tracker.db.models import TrackedCompany
from tracker.profiles.seed import ensure_company_profile


class Agreement(Protocol):
    """The person's answer to one company's follow dialog."""

    @property
    def slug(self) -> str: ...
    @property
    def text(self) -> str: ...
    @property
    def locale(self) -> str: ...
    @property
    def scan_on_schedule(self) -> bool: ...


@dataclass
class Applied:
    """What a selection changed, for the scans asked for after its commit."""

    #: Every tracked company by slug, as the selection left it.
    tracked: dict[str, TrackedCompany]
    #: The rows it created; each starts followed.
    added: list[TrackedCompany] = field(default_factory=list)
    #: Companies that were tracked and not followed, and now are.
    followed_now: list[str] = field(default_factory=list)
    #: Companies that were followed, and now are not.
    unfollowed_now: list[str] = field(default_factory=list)

    @property
    def started(self) -> list[TrackedCompany]:
        """Every company this selection started following."""
        return [*self.added, *(self.tracked[slug] for slug in self.followed_now)]


async def apply_selection(
    session: AsyncSession,
    tracked: dict[str, TrackedCompany],
    *,
    follow: Collection[str],
    unfollow: Collection[str] = (),
    agreements: Sequence[Agreement] = (),
) -> Applied:
    """Follow `follow` and unfollow `unfollow`, recording `agreements` first.

    `tracked` is the roster as read under this transaction. Every new row is
    resolved before any is added, so a company that cannot be followed leaves
    nothing half applied; a `CompanyError` (a `ConsentRequired` among them)
    means the caller rolls back. An unfollowed row is paused, never deleted,
    so its history stays, and an agreement is kept on unfollow, so following
    again never asks again.
    """
    desired = set(follow)
    fields_to_add = [resolve_company(catalog_slug=slug) for slug in sorted(desired - set(tracked))]

    applied = Applied(tracked=dict(tracked))
    for fields in fields_to_add:
        row = await add_company(session, fields)
        applied.tracked[row.slug] = row
        applied.added.append(row)
    # Agreements first, then the transitions they unlock. A row this
    # selection created starts out followed, so it is checked like a
    # transition: it is one.
    for agreement in agreements:
        if agreement.slug not in desired or agreement.slug not in applied.tracked:
            raise CompanyError(f"consent for '{agreement.slug}', which this selection does not follow")
        record_consent(
            applied.tracked[agreement.slug], agreement.text, locale=agreement.locale,
            scan_on_schedule=agreement.scan_on_schedule,
        )
    created = {row.slug for row in applied.added}
    for slug in sorted(desired):
        row = applied.tracked[slug]
        if not row.enabled or slug in created:
            require_consent_to_follow(row)
        if not row.enabled:
            applied.followed_now.append(slug)
        row.enabled = True
    for slug in sorted(set(unfollow) & set(applied.tracked)):
        row = applied.tracked[slug]
        if row.enabled:
            applied.unfollowed_now.append(slug)
        row.enabled = False
    for row in applied.added:
        await ensure_company_profile(session, row.slug, row.display)
    return applied
