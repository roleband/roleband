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
  modelled on `binding_attention._burst`); a followed company whose own board is
  flagged gone, empty or stale concludes nothing (`flagged_companies`); an
  answer we did not get is never an answer (`apply_answer`).
- **Where a complete listing can speak for the posting, the claim only asks for
  it.** A followed company whose stable binding has earned closure authority and
  owns the posting gets its next listing read requested through the scheduler
  (`SyncScheduleState.manual_requested_at`, which the scheduler drains ahead of
  everything else), at most once per company per pass and not again inside one
  closing window. The read records the miss, and `close_missing` closes. A
  closed posting whose provider still lists it is never reopened by the sweep:
  its company is queued the same way, and only a listing may reopen.
- **Where none can, the sweep closes it, under a second basis.** A posting at a
  company outside the roster, at a company whose binding has not earned closure
  authority, or that the binding does not own, is closed by
  `repo.close_provider_stated` with `ClosureBasis.PROVIDER_STATED_NOT_LISTED`.
  It records status, `closed_at` and the basis, and writes the closing event
  with the evidence and the two answers' times in its detail. It has no run: the
  event and the posting's `closure_run_id` are null, and no `ScrapeRun` is
  invented, because `last_scan_at` counts every scope and a run row would claim
  a scan that read no listing. The sweep is its only caller and a test holds it.
- **A listing that saw the posting after the provider first denied it wins.** If
  `jobs.last_seen` is later than the start of the streak, the sweep does not
  close; the two disagree, and it waits.
- **The closing is announced as a scan's closing is.** The same classification
  (`notifications/events.classify_event`), including the rule that a posting
  closing while its role stays listed elsewhere is not a closed role, runs for
  the event, written in the same transaction as the closing, so one never exists
  without the other (`notifications/store.notify_closings`).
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
- `jobs.status` has two writers, and only the second is new. Its scope is the
  postings the first cannot reach, and its basis is recorded on the posting and on
  the event, so a later reader can tell which authority said so.
- Nothing a person does starts a read, and nothing here reopens a posting.
- A board that is flagged stale, including one a listing can never read in full,
  concludes nothing: the sweep waits rather than closing on a provider's word
  where the company's own state is in doubt.
- Enforced by `tests/test_posting_claims.py`. The providers that answer are still
  Greenhouse, Ashby and SmartRecruiters' walled API; a company at any other
  provider is closed by listings alone.

## Alternatives considered

- **Close on the first gone answer.** It would close hours sooner and wrongly on
  every provider wobble. A person finds out about a false closing when the role
  they were working on disappears, which is worse than a day's wait.
- **Let the sweep close everywhere a provider answers.** It would make two
  closure authorities race on the same postings and let a provider's outage
  overrule a complete listing that still lists the role. Restricting it to
  postings no listing reaches keeps one authority wherever a listing speaks.
- **Escalate only, never close.** Simple, and enough for followed companies, but
  it leaves a tracked role at an unfollowed company open for as long as it is
  tracked, which was the defect.
- **Record the sweep as a scan run so the existing notification path takes it.**
  A run row would move `last_scan_at` and tell the header a listing was read.
  The notification gained a second way in, by events, instead.
- **Reopen a posting the provider lists again.** A reopen from anything but a
  listing scan lets the screen swing between closed and open on a provider's
  answer; the sweep asks for the listing and the listing decides.
