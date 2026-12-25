# 0069: Gone quiet is the company's silence, Stalled is the person's

## Context

A person looking at their applications asks two questions: who has not answered
me, and what have I left lying around. They lead to different acts: chase the
company or let it go, and pick the role up or drop it.

One clock, the last change of any kind to a role, answers neither. It restarts
when the person raises a priority, writes a note or plans a step, so tidying a
silent application makes the silence disappear.

## Decision

- **Two states, told apart by whose move it is.** In Applied and Interviewing
  the company's: the role can go *quiet*. In Researching and Offer the person's:
  the role can *stall*. No stage is in both. Considering and the endings are in
  neither: a list of maybes grows old without anything being wrong.
- **Quiet counts from the last contact** (`db/queries/contact.last_contact`): a
  move to a stage, an application sent, a comment, a step ticked done, and a
  round added, held or given its outcome. A priority, the notes and a planned
  step are not contact. A round that is booked, or that waits for the person to
  say how it went, is no silence.
- **Stalled counts from the last thing done to the role**, unless a step or a
  round still to come says when the person means to go on.
- **One answer everywhere.** The Board's filters, their counts and the words on
  a card read `lullOf`; the reminder reads the same contact with the same days.
  The reminder alone skips a role with a follow-up date, because that date has
  its own reminder.

## Consequences

- A card in a filter always says why it is there, and for how long.
- A comment counts as contact whoever wrote it and whatever it says, so a
  remark to oneself in the comments restarts the count. Notes are the place for
  those.
- A round's outcome has no date of its own, so the round's last edit stands in
  for it.
- `backend/tests/test_pursuit_quiet_db.py` and `test_applications_db.py` hold
  what counts as contact; `board.test.ts` holds both states; the shared
  `pipeline_rules.json` holds the days equal on both sides.

## Alternatives considered

- **One filter for anything untouched.** Mixes the two questions, and hides a
  silent company behind the person's own edits.
- **Count from the day the stage began.** Simple, but a role whose recruiter
  wrote yesterday would read as silent for weeks.
- **Leave out a silent application that has a next step.** The step is the
  person's plan, not the company's answer: the company is still silent, and
  the card shows both.
