# 0051: An application's interview rounds are a sequence, each with its own preparation

## Context

A person usually knows the shape of an interview loop (a screen, a technical
round, a panel) before the recruiter books each date, so a round needs a place
of its own even while its date is unknown, and a date that moves must not
reorder the loop. Preparing for a round draws on what the radar already knows
of the role (the skills its posting asks for, its comp band at the posting's
level and place, its company), which changes as the posting does, while what
the person has prepared belongs to that one round. Every reader of a round
(the board card, Up next and its month, the calendar file, History, the CLI)
meets both dated and undated rounds.

## Decision

- A round has a place among its application's rounds, `position`, 1 for the
  first with no gaps. A new round is placed after the last; a new date, or
  none, never moves a round; removing one closes up the rounds after it. The
  Workspace and `GET /api/applications/{job_id}` list rounds in that order.
- `scheduled_at` is optional. A round with no date yet is never all-day, is on
  no day of Up next, its month or the calendar read (as a step with no day is
  on none), has no calendar file, and is never `next_interview` or
  `awaiting_outcome`. The board card, `applications.board` and `pursuits.get`
  name the first such round with no outcome as `unscheduled_round`, with its
  position and a null date.
- A round keeps a calendar name, `calendar_uid`, for as long as it exists: the
  UID of its calendar file. A round from before this change keeps the UID its
  file was already saved under; a new one gets a random one, so two
  installations never share a UID in one calendar.
- The next round to come in the sequence shows a preparation checklist built
  in the dashboard from the role's page: the posting's most important skills, its comp band at the
  posting's level and place, and its company's page. A round stores only the
  keys ticked (`prepared`: `skill:<slug>`, `pay`, `company`). A new round
  starts from every key the rounds before it ticked; its notes start from the
  latest earlier round's notes, else the outline.

## Consequences

- The order a person sees is the order they built, and a reschedule cannot
  reorder a loop. There is no way yet to move a round to another place: a new
  round always goes last, so putting a round earlier means deleting the rounds
  after that place and adding them again in order.
- The checklist follows the role as it is: a skill the posting no longer asks
  for stays visible on a round that ticked it, named from its slug, and a comp
  band the role no longer shows is not listed. Agents read what was ticked,
  not the checklist's words.
- The downgrade stops while a round has no date, rather than drop it.
- `backend/tests/test_interview_rounds_db.py` holds the sequence, the optional
  date and the preparation; `test_upgrade_rehearsal.py` the migration;
  `tests/ux/interview-rounds.spec.ts` the Workspace with three rounds whose
  middle one has no date.

## Alternatives considered

- **Order by date, undated rounds last.** A round booked later than the one
  after it would jump the loop, and every undated round would sort to the end
  whatever its place.
- **A placeholder date for an unknown one.** Up next, the calendar file and the
  reminders would treat it as real.
- **Build the checklist on the server.** The words are the dashboard's, the
  role's page already holds every input, and storing the built items would
  freeze a comp band that changes with the market.
- **Copy the earlier round's notes into a new round.** Every round would repeat
  the same text in the Workspace; starting the form from them keeps one copy
  until the person changes it.
