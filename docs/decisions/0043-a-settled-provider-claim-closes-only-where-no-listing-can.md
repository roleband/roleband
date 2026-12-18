# 0043: A settled provider claim closes a posting only where no complete listing can

## Context

A posting's closing reaches a person through one authority: a complete listing
that does not list it twice, at least `closure_second_miss_min_hours` apart
(`close_missing` behind `scan_may_close`). That is, at the default, at least twenty hours after the
employer took the role down, and it never happens for a posting at a
company the person no longer follows, because nothing reads that company at all.

The posting sweep asks each tracked posting's own provider whether it still has
it, and records the answers (the record this decision builds on, the one about
asking a tracked posting directly). Its gone answers are the provider's own
word: Greenhouse's posting route answering 404 or 410, SmartRecruiters' Posting
API stating `active: false`, Ashby's board feed no longer holding the posting.
Measured against the roster's own closings, a gone answer is not noise on those
three providers: every posting the roster had closed was gone at the provider,
no closed posting was listed, and gone answers held from one sweep to the next
without flapping. The same measurement found postings gone at the provider and
open on the Board at companies nobody follows, which no listing will ever close.

What a person must never see is a provider's bad few hours read as an employer
taking a role down.

## Decision

- **A claim is settled by two gone answers from two different sweeps, at least
  `posting_check_settle_hours` (six) apart.** Until then it is a counter in
  `posting_check`: nothing is published, nothing is notified, no status moves.
- **Four rules each stop a claim alone**, each a function in
  `workflows/posting_checks`: the two-sweep gap (`is_settled`); a provider
  answering gone for five or more of the open tracked postings it serves in a
  pass and for half or more of them is a provider's bad hour, and the pass
  concludes nothing for it, leaving every streak as it was (`burst_providers`,
  on the same share as a binding's outage, `binding_attention.is_outage_share`);
  a followed company whose own board is flagged gone, empty or stale concludes
  nothing (`flagged_companies`); an answer we did not get is never an answer
  (`apply_answer`). A withheld answer is recorded as `withheld`, apart from no
  answer, and `posting_check.withheld_since` marks when a burst first held the
  posting back.
- **A burst holds a posting back for a bounded time.** An outage ends in hours;
  a provider still answering gone for the same posting
  `posting_check_burst_hours` (forty-eight) after the burst first held it back
  is telling the truth, as it is when many roles at one provider are filled at
  once, and its answers count from then on (`burst_expired`, `is_withheld`). A
  listed answer ends the hold. A flagged board has no such exit: its company's
  own state is in doubt until its listing says otherwise.
- **Where a complete listing can speak for the posting, the claim only asks for
  it.** A followed company whose stable binding has earned closure authority and
  owns the posting gets its next listing read requested through the scheduler
  (`SyncScheduleState.manual_requested_at`, which the scheduler drains ahead of
  everything else), at most once per company per pass and not again inside one
  closing window. The read records the miss, and `close_missing` closes. A
  request the scheduler declines (its provider is paused or denied by policy) is
  counted as `declined` and not marked as asked, so the claim is asked again on
  a later pass. A posting a listing closed whose provider still lists it is never
  reopened by the sweep: its company is queued the same way, and only a listing
  may reopen.
- **A listing that asks one place at a time speaks only for those places.**
  Sources such as Microsoft, Apple and Amazon list one query per tracked place
  they have a query for, so their read is complete over those places and no
  more, and `close_missing` is held to that (`resolve_closure_scope` with
  `queried_places`). A claim is routed by the same scope, read from the same
  rules as the read (`listing_places` and `picks_for` for the places the read
  is configured with, `planned_places` for the manifest entries it runs), so a
  posting the listing cannot list is never asked for: a read that cannot reach
  it would leave the claim waiting until the horizon.
- **Where none can, the sweep closes it, under a second basis.** A posting at a
  company outside the roster, at a company whose binding has not earned closure
  authority, that the binding does not own, or that lies outside the places
  its listing asks about, is closed by
  `repo.close_provider_stated` with `ClosureBasis.PROVIDER_STATED_NOT_LISTED`.
  It records status, `closed_at` and the basis, and writes the closing event
  with the evidence and the two answers' times in its detail. It has no run: the
  event and the posting's `closure_run_id` are null, and no `ScrapeRun` is
  invented, because `last_scan_at` counts every scope and a run row would claim
  a scan that read no listing. The sweep is its only caller and a test holds it.
- **The sweep's own closing stays answerable.** A posting the sweep closed is
  asked again until the horizon, because no listing will ever read it. If its
  provider serves it, the sweep reopens it (`repo.reopen_contradicted`, the
  sweep its only caller): only a closing under
  `PROVIDER_STATED_NOT_LISTED`, never one a listing made, with a reopened event
  that has no run and is announced as a repost is. The same word that closed it
  is the only one that can take it back. A listing's own sighting reopens it as
  well, as it reopens any closing.
- **A listing that saw the posting after the provider first denied it wins.** If
  `jobs.last_seen` is later than the start of the streak, the sweep does not
  close; the two disagree, and it waits.
- **The closing is announced as a scan's closing is.** The same classification
  (`notifications/events.classify_event`), including the rule that a posting
  closing while its role stays listed elsewhere is not a closed role, runs for
  the event, written in the same transaction as the closing, so one never exists
  without the other (`notifications/store.notify_sweep_events`, which announces
  the sweep's reopenings the same way).
- **What a pass learns is kept as it learns it.** Each company's answers commit
  once that company has been asked, and each claim commits as it concludes, so a
  pass that dies keeps every answer before it and holds no row locked from one
  claim to the next. A gone answer is written in full only once the whole pass
  has shown whether its provider was in a burst.
- **The ladder ends.** A closing the provider agrees with, and a closing the
  sweep made, leave the queue (`posting_check.settled_at`, `settled_as`);
  nothing is asked about a closed posting two weeks after it closed, nor about a
  claim no listing answered two weeks after it began (`posting_check_horizon_days`).
  A listing that reopens a posting starts its ladder over.

## Consequences

- A role the person tracks at a company they no longer follow can be closed at
  all. One at a followed company whose binding may close it gets its listing
  read sooner, once the provider has said so twice, and the same authority as
  today closes it. One at a followed company whose binding may not close it is
  closed by the sweep, and one whose binding is being reconciled waits.
- `jobs.status` has two closing authorities, and only the second is new. Its
  scope is the postings the first cannot reach, and its basis is recorded on the
  posting and on the event, so a later reader can tell which authority said so.
- Nothing a person does starts a read, and nothing here reopens a posting a
  listing closed.
- A board that is flagged stale, including one a listing can never read in full,
  concludes nothing: the sweep waits rather than closing on a provider's word
  where the company's own state is in doubt.
- Enforced by `tests/test_posting_claims.py`. The providers that answer are the
  ones whose adapter implements the ask (`CHECK_PROVIDERS`, derived from who
  overrides `check_postings`), and
  [decision 0044](0044-a-tracked-posting-is-asked-about-directly.md) owns why a
  posting is asked about at all; a company at any other provider is closed by
  listings alone. Most of them answer from the posting's own address, where a
  404 reads as gone and every other status as no answer; Ashby answers for a
  whole board and SmartRecruiters' API states the posting's own `active` field.
- What that 404 proves is narrower than "the employer took the posting down",
  which is the reason a settled claim needs two passes and the pass-wide rules
  above. A provider answers the same 404 for a board it no longer knows: a
  renamed Lever site, or a tenant moved between Lever's two regional
  namespaces, answers it for every posting at once. A board-wide fault reaches
  the person as nothing, because a provider whose tracked postings mostly
  answer gone together is a provider having a bad hour, and a company whose own
  board is flagged concludes nothing.

## Alternatives considered

- **Close on the first gone answer.** It would close hours sooner and wrongly on
  every provider wobble. A person finds out about a false closing when the role
  they were working on disappears, which is worse than a day's wait.
- **Let the sweep close everywhere a provider answers.** It would make two
  closure authorities race on the same postings and let a provider's outage
  overrule a complete listing that still lists the role. Restricting it to
  postings no listing reaches keeps one authority wherever a listing speaks.
- **Escalate every followed company's claim, whatever its listing covers.** A
  claim about a posting outside the places a per-place listing asks about would
  ask for a read that cannot list it, and lapse after the horizon with the
  person never told.
- **Escalate only, never close.** Simple, and enough for followed companies, but
  it leaves a tracked role at an unfollowed company open for as long as it is
  tracked, which was the defect.
- **Record the sweep as a scan run so the existing notification path takes it.**
  A run row would move `last_scan_at` and tell the header a listing was read.
  The notification gained a second way in, by events, instead.
- **Reopen any posting the provider lists again.** A reopen from anything but a
  listing scan lets the screen swing between closed and open on a provider's
  answer wherever a listing also speaks; the sweep asks for the listing and the
  listing decides. Only the sweep's own closings, which no listing reaches, are
  reopened on the provider's word.
- **Withhold a burst for as long as it lasts.** A provider that fills many roles
  at once would then never have them closed. The time bound keeps an outage
  from closing anything and lets a real wave of closings through two days late.
