# 0064: A tracked role follows its company to a new board

## Context

A company that moves its careers page lists its roles again under new ids. The
old postings are on no board any more, so two complete reads of the new one
close them ([0035](0035-a-moved-careers-page-is-followed-without-asking.md)).
Duplicate detection links a role to its old posting, but only between stored
postings, and a scan that stored only what the person's scope covers would miss
a tracked role outside it, as one saved before they changed their places is. Its
new posting would be dropped, nothing would link the two, and the pipeline would
report a closing for a role that is still up.

## Decision

- **A scan keeps a posting whose title is that of a tracked role its company's
  last board left behind**, whatever the scope and its exclusions say
  (`lineage.moved.load_left_behind`, `SourceLookups.left_behind`). Its scope
  flag stays what the scope says, so the Board does not change. A role that had
  closed before the board retired did not move, and is not looked for. A source
  that lists one place at a time is asked for that role's places too
  (`listing_places`), or its new posting would never be read.
- **Whether the two are one role stays duplicate detection's decision.** There
  is no second matching rule.
- **A linked role reads as moved, not closed.** The pipeline names the new
  posting and opens it (`ApplicationCard.moved_to`), and the old posting's
  closing announces the new one, once: nothing more is said if that one has
  already rung.
- **An open posting of the same title that is not linked reads as "may have
  moved".** Level words count, and a pair a person rejected is not offered. The
  old posting's closing still rings, since the role may be gone.

## Consequences

- The application stays on the old posting. The person's stage, notes and dates
  do not move, and the new posting is one step away.
- A company with many openings of one title stores each of them once the person
  tracks one, out of scope. Their detail reads share the top picks' budget.
- A role renamed on the new board is not found by its title, and closes as
  before. One listed there under another level is kept, since the title compared
  leaves level words out, but duplicate detection does not link it and it is not
  offered as a possible move, so the old posting closes too.

## Alternatives considered

- **Hold the old posting open until the person decides.** A company that moved
  and dropped the role would keep it open for good.
- **Move the application to the new posting.** A wrong link would carry the
  person's own record to another role.
- **Store the whole new board.** It fills the database with postings the person
  excluded, to find the few they track.
