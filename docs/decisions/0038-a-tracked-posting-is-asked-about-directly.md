# 0038: A tracked posting is asked about directly, and the answer closes nothing

## Context

A posting's state reaches a person through the listing reads: a company's whole
board is read, and a posting absent from two complete readings at least
`closure_second_miss_min_hours` apart closes. With a daily reconcile cadence
that is twenty to forty-eight hours after the employer took the posting down.
For a role the person is working on, that window is the one where they write a
follow-up, prepare for an interview or wait for a reply on an opportunity that
no longer exists.

Three of the providers answer about a single posting directly: Greenhouse's
posting route 404s for a posting its board no longer serves, SmartRecruiters'
Posting API states the posting's own `active` field, and Ashby answers for a
whole board in one request, where absence is the answer. The postings a person
tracks are tens, not thousands, so asking about all of them costs a fraction of
one company's listing read.

Two further facts shaped this. Following a company is what puts it on the scan
roster (`is_followed()` is `get_active_targets`), so a tracked posting at a
company the person stopped following is read by nothing at all and its state
can never change again. And a provider having a bad few hours looks exactly
like an employer taking a role down, if a single answer is allowed to conclude
anything.

## Decision

- The postings the person tracks (`notifications/tracked.tracked_job_ids`) are
  asked about on their own schedule, four times a day
  (`posting_check_cadence_seconds`), in a supervisor lane of its own
  (`posting_checks`). Nothing a person does starts an ask: there is no
  `OnRequest` schedule and no read on opening a posting, so no screen ever
  waits on a careers site.
- The queue is the tracked set, not the follow roster. A tracked posting at an
  unfollowed or paused company is in it, because it is the posting no listing
  read reaches. The source policy still decides every ask
  (`collection_access`), so a walled provider is asked only with the user's
  consent and a denied one never.
- A source joins by implementing `BaseAdapter.check_postings`, which answers a
  batch, and `CHECK_PROVIDERS` is derived from who overrides it. The batch is
  the unit because one provider answers for a board and the others per posting.
- The ask has no authority over a posting's status. `jobs.status` keeps its one
  writer, `close_missing` behind a complete listing. The pass writes
  `posting_check` and nothing else: the last answer, the evidence behind it,
  the streak of GONE answers and when the streak began, consecutive failures,
  and when to ask again.
- An answer we did not get is UNKNOWN, which is a fact about us: it records a
  failure, backs the next ask off, and leaves the streak as it was. A board
  body we cannot read answers nothing about any of its postings, so an empty or
  broken feed never reads as a board of postings gone at once.

## Consequences

- The record is gathered, and measurable, before anything acts on it:
  `scripts/check_posting_checks.py` reads the answers against the roster's own
  verdict, which is what a closing path has to justify itself against.
- A person sees nothing new from this alone. A closing that cites a settled
  claim is a separate decision, with the evidence this pass produces behind it.
- `docs/architecture.md` (Completeness and closure) states that the pass holds
  no authority. `docs/sources.md` owns the register the asks are gated by; the
  routes used here were already recorded surfaces.
- The published SmartRecruiters board (`smartrecruiters`) has no measured
  per-posting signal of its own and stays out: its posting page answers 200 for
  a posting that is gone. Only the walled Posting API
  (`smartrecruiters_api`) answers, and only for a company whose user consented.
