# 0044: A tracked posting is asked about directly, and the answer closes nothing

## Context

A posting's state reaches a person through the listing reads: a company's whole
board is read, and a posting absent from two complete readings at least
`closure_second_miss_min_hours` apart closes. With a daily reconcile cadence
that is twenty to forty-eight hours after the employer took the posting down,
and longer when a scan fails: a failed listing read resets the miss count, so
two further complete readings have to miss the posting before it closes.
For a role the person is working on, that window is the one where they write a
follow-up, prepare for an interview or wait for a reply on an opportunity that
no longer exists.

Several providers answer about a single posting directly, each in its own way:
Greenhouse's posting route 404s for a posting its board no longer serves,
SmartRecruiters' Posting API states the posting's own `active` field, Ashby
answers for a whole board in one request, where absence is the answer, and the
Eightfold template, which Microsoft's careers site also runs under its own
name, answers 404 on its detail API for a position id it does not serve. The
postings a person tracks are tens, not thousands, so asking about all of them
costs a fraction of one company's listing read.

Which providers these are is a measurement, not a choice, and no document holds
the list: `CHECK_PROVIDERS` is derived from the adapters that override
`check_postings`, and a provider joins by being measured. Those named above are
the ones that decided this; the providers added since are under Consequences. A
page is asked only where its status distinguishes a posting that is gone, which
is why Amazon's and Jibe's are and the rest are not: a careers site built as a
single-page app renders before it knows whether the posting exists, and answers
200 for any address at all.

Two further facts shaped this. Following a company is what puts it on the scan
roster (`is_followed()` is `get_active_targets`), so a tracked posting at a
company the person stopped following is read by nothing at all and its state
can never change again. And a provider having a bad few hours looks exactly
like an employer taking a role down, if a single answer is allowed to conclude
anything.

## Decision

- The postings the person tracks (`notifications/tracked.tracked_job_ids`) are
  asked about on their own schedule, in a supervisor lane of its own
  (`posting_checks`) that the supervisor starts every six hours. A posting
  answered in one pass is due again after `posting_check_cadence_seconds`,
  which is a separate control: it decides a posting's turn, not how often the
  lane runs. Nothing a person does starts a check: there is no
  `OnRequest` schedule for the lane. Opening a posting whose text was never
  read still reads it, and that screen does wait; [SECURITY.md](../../SECURITY.md)
  lists both reads.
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
  no authority. `docs/sources.md` owns the register the asks are gated by; each
  route used here is recorded there as its provider's one-posting surface, with
  robots evidence that `scripts/check_source_review.py` re-reads.
- Lever, Amazon and Jibe answer from the posting's own address: it returns the
  posting, or a page that stands for it, while it is up and a plain 404 once it
  is not. Jibe's page, and Amazon's on amazon.jobs, are read for their status
  and nothing else; Lever serves JSON, so a 200 counts only when the body
  carries the posting we asked about. No words on a page are ever read as
  closure: every textual "gone" marker measured on a live page was a false
  positive. An answer counts only when the address it landed on is still the
  posting's.
- amazon.jobs answers by status only to a client that does not ask for HTML:
  one whose `Accept` names `text/html` is sent on to Amazon's candidate site,
  `atoz.amazon`, which answers 200 for any id. The ask names no content type.
  Where Amazon sends it to `atoz.amazon` anyway, status says nothing, and the
  job record in the page's own state is read instead: a record for the id
  asked about is the posting, and a record under that id with every field
  null is gone. Any other page, a record for another id, or one missing a
  field or only partly filled, is no answer.
- Google's posting page answers 200 for any id, and shows other jobs beside the
  message that this one was not found. Neither the status nor the message is
  read: the page carries the record it asked its own data service for, by the
  posting's id, and an empty record is gone. It counts only where the page
  also carries the first jobs of the search with at least one job in them, so a
  service with nothing to say about any job is no answer. Google is walled, so it is asked
  only with the person's agreement, like its listing.
- The published SmartRecruiters board (`smartrecruiters`) has no measured
  per-posting signal of its own and stays out: its posting page answers 200 for
  a posting that is gone. Only the walled Posting API
  (`smartrecruiters_api`) answers, and only for a company whose user consented.

## Alternatives considered

- **Read the whole board more often.** Shortening
  `sync_reconcile_cadence_seconds` would narrow the same window for every
  posting, but it multiplies a full board read per company followed, and it
  still reaches nothing at a company the person stopped following, which is
  where the window never ends.
- **Let a settled streak of GONE answers close the posting.** It is the point
  of gathering the record, and it stays a separate decision: `jobs.status` has
  one writer today, and a second one has to justify itself against measured
  answers rather than against an expectation of them.
- **Ask when the person opens the posting.** The answer would be freshest
  exactly when it is read, but it puts a careers site between a tap and a
  screen, and it tells the person nothing on the postings they are not looking
  at, which is where a dead role does its damage.
- **One request per posting for every source.** Ashby documents no route for a
  single posting, and its board answers for all of them at once, so a batch
  contract costs one request where per-posting asks would cost one per posting
  or leave the provider out.
