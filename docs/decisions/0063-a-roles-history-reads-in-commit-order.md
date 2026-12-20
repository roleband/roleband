# 0063: A role's history reads in commit order

## Context

A role's History, its record of stays (decision
[0054](0054-an-application-is-counted-by-its-record.md)), the board's card and the
removal an Undo answers (decision
[0062](0062-a-role-leaves-the-pipeline-and-keeps-its-record.md)) all read the role's
`pursuit_events`, and History lists its `pursuit_comments` beside them. Writes to one
role are serialised by the role write lock, but a transaction can begin before
another takes and releases that lock. A row stamped with `now()`, the start of its
transaction, can then read as older than a row committed before it: a return sorts
before the removal it answers, the stay closes early and the time away is lost. One
write can also hold several events in an order that matters, such as a return and
then the stage move that brought the role back.

## Decision

- **A role's events and comments are stamped at the insert** (`clock_timestamp()`).
  Every writer inserts under the role's lock, so the stamps follow the commits and
  the rows of one write keep their write order, unless the system clock moves
  backwards.
- **A read of one role's events orders by `id`**, which is assigned at the same
  insert and stays in commit order whatever the clock does: the record's stays, the
  board's last change and the stage an ending came from, the stage a card last
  entered, the removal an Undo reads, a notes writing session and the time History
  gives it.
- **History, which mixes comments with events, sorts by time** and breaks a tie by
  `id`; it is the one read of a role's rows by time.
- **A stay whose stamps run backwards has no length**: the funnel's time in stage
  leaves it out rather than counting a negative span.

## Consequences

- Rows stored before the stamps changed keep them; read by `id`, they still come in
  commit order, so no history is rewritten.
- A reader added later orders one role's events by `id`, not by `created_at`.
- `backend/tests/test_pursuit_event_order_db.py` holds the overlapping writes, the
  order within one write, History's order, rows whose stamps disagree with their
  ids, and the funnel's backwards stay.

## Alternatives considered

- **Stamp only the event that answers another later** (a return after its removal).
  Sorts the stage move written after the return, in the same transaction, ahead of
  it.
- **Keep `now()` and order every read by `(created_at, id)`.** Leaves the overlap in
  place: a transaction that began before another's commit still sorts before it.
- **Order History by `id` too.** Comments and events have separate sequences, so
  only time can merge them.
