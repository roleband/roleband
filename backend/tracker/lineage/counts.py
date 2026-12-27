"""Shared lineage-aware predicates for the counting/metric call sites.

One definition of "is this a NEW job vs a repost successor" and one definition of
the effective age clock, so demand, velocity, /api/stats, the board filter, and the
serializer all agree. A job is "new" when it is standalone or the original of its
lineage; it is a repost/duplicate when it is a later member. Aging accrues across
the lineage via coalesce(lineage_first_seen, first_seen).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from sqlalchemy import Select, and_, false, func, or_, select, true, tuple_
from sqlalchemy.orm import aliased

from tracker.db.models import Job, JobPlaceSetMember

# SQL fragment for the effective first_seen, assuming the jobs table alias is `j`.
EFFECTIVE_FIRST_SEEN_SQL = "coalesce(j.lineage_first_seen, j.first_seen)"


_PEER_MEMBER = aliased(JobPlaceSetMember)
_PEER = aliased(Job)


def place_set_later(
    *, eligible: Callable[[Any], list] | None = None, scope: Callable[[Any], Any] | None = None,
) -> Select:
    """Ids of the postings another member of their place set comes before.

    A place set is one role, so every count and the Board show it
    once, through its first member: the earliest `first_seen` (then id) among
    the members in the same status and scope as this one that pass
    `eligible`. A posting listed here is a set's later member; one in no set
    never is. The peer must share status and scope because the
    rebuild only runs between scans: a member that just closed, or one at a
    place out of scope, never hides the open, in-scope row the person can see.

    `scope(peer)` is the reader's own scope in place of the Board's
    `in_scope`, for a reader with a scope of its own (the top picks feed):
    the peer must then share that scope's answer, not the Board's.

    `eligible(peer)` returns the conditions a peer must meet to represent the
    set: the request's posting-level filters, built by the same function that
    filters the row (`db/queries/jobs.py::posting_conds`), so a filter selects
    the member that passes it instead of hiding the role behind an earlier
    member that fails it. None: every member is eligible, the
    unfiltered Board and every count.

    The later members are found once per statement, over the members alone:
    each set's members in one status and scope, eligible ones first, then by
    `first_seen` and id, so the first in that order is the earliest eligible
    member, and a member is later when that one came before it (by
    `first_seen`, then id), eligible or not. A member compared row by row
    with its peers lets the planner, on statistics that undercount the
    tables, pair every open posting with every other.
    """
    admitted = (
        func.coalesce(scope(_PEER), false()) if scope is not None else _PEER.in_scope
    ).label("in_scope")
    passes = (
        func.coalesce(and_(true(), *eligible(_PEER)), false()) if eligible is not None else true()
    ).label("passes")
    # Each member's posting is read by its id. OFFSET 0 keeps the planner from
    # turning this lookup into a join that may scan every posting, so the rule
    # reads the members' postings and no others, however long the history.
    peer = (
        select(_PEER.id, _PEER.first_seen, _PEER.status, admitted, passes)
        .where(_PEER.id == _PEER_MEMBER.job_id)
        .offset(0)
        .lateral("place_set_peer")
    )
    window = {
        "partition_by": (_PEER_MEMBER.set_id, peer.c.status, peer.c.in_scope),
        "order_by": (peer.c.passes.desc(), peer.c.first_seen, peer.c.id),
    }
    ranked = (
        select(
            peer.c.id.label("id"),
            peer.c.first_seen.label("first_seen"),
            func.first_value(peer.c.passes).over(**window).label("first_passes"),
            func.first_value(peer.c.first_seen).over(**window).label("first_first_seen"),
            func.first_value(peer.c.id).over(**window).label("first_id"),
        )
        .select_from(_PEER_MEMBER)
        .join(peer, true())
        .where(_PEER_MEMBER.status == "auto")
        .subquery("place_set_ranked")
    )
    return select(ranked.c.id).where(
        ranked.c.first_passes.is_(True),
        tuple_(ranked.c.first_first_seen, ranked.c.first_id) < tuple_(ranked.c.first_seen, ranked.c.id),
    )


def place_set_outranked(
    *, eligible: Callable[[Any], list] | None = None, scope: Callable[[Any], Any] | None = None,
):
    """ORM clause: another member of this posting's place set comes first
    (`place_set_later`)."""
    return Job.id.in_(place_set_later(eligible=eligible, scope=scope))


def place_set_member_in(job_ids):
    """ORM clause: this posting, or another member of its place set, is in
    `job_ids` (a select of ids). Hiding any member hides the role
    (a role-level rule, evaluated per set), so a place
    filter cannot bring it back through a sibling.

    The members are read once per statement, each set asked whether one of its
    own is in `job_ids`. Members joined to members leave the planner free to
    pair every one with every other when its statistics undercount them."""
    member = (
        select(
            _PEER_MEMBER.job_id,
            func.bool_or(_PEER_MEMBER.job_id.in_(job_ids)).over(partition_by=_PEER_MEMBER.set_id).label("holds_one"),
        )
        .where(_PEER_MEMBER.status == "auto", _PEER_MEMBER.set_id.isnot(None))
        .subquery("place_set_holding")
    )
    return or_(Job.id.in_(job_ids), Job.id.in_(select(member.c.job_id).where(member.c.holds_one)))


def is_new_job_clause():
    """ORM clause: the job counts as a genuinely new opening."""
    return or_(Job.lineage_role.is_(None), Job.lineage_role == "original")


def is_repost_job_clause():
    """ORM clause: the job is a later member of a lineage (repost or duplicate)."""
    return Job.lineage_role.in_(("repost", "duplicate"))


def event_bucket(
    event_type: str,
    lineage_role: str | None,
    *,
    later_in_place_set: bool = False,
    new_listing: bool = False,
) -> str | None:
    """Route a lifecycle event to a demand counter, lineage-aware.

    A role's creation (`opened` by a scan, `added` by a scope change) is new
    demand only when the role is listed recently by the Board's rule
    (`new_listing`): a first read's find or a posting listed long before we
    stored it is not. On a repost/duplicate successor it is NOT new demand:
    it moves to the reposted bucket, which also collects `reopened`
    (same-req_id re-listing). A place set's later member is neither: the
    role is listed once, in several places, so its opening and re-listing
    are the first member's.
    """
    if later_in_place_set and event_type in ("opened", "added", "reopened"):
        return None
    if event_type in ("opened", "added"):
        if lineage_role in ("repost", "duplicate"):
            return "reposted_count"
        return "new_count" if new_listing else None
    if event_type == "closed":
        return "closed_count"
    if event_type == "reopened":
        return "reposted_count"
    return None
