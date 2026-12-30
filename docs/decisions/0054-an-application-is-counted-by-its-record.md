# 0054: An application is counted by its record

## Context

Every write to a pursuit is a `pursuit_events` row with the stage before and
after it, the actor and the time. The funnel in Insights (how many
applications reached each stage, how long they stayed, where they stopped)
and the Pipeline's weekly review (what moved, what did not, what is due) both
read that history back, and the two must never count one move differently.

The history does not answer every question by itself. Any move is allowed, so
an application can skip a stage, come back to one, end, and reopen. An
assistant or the posting's Apply step can record an application straight at
Applied, in the same write that saves it, so its record starts there. Most
writes change something other than the stage. A person who takes the star off
a role at Considering removes it from the board.

## Decision

One record per application, built in `agents/pipeline_record.py` and read by
both views:

- **Who is counted:** the applications the board shows: a pursuit past
  Considering, or a starred role. A role unstarred at Considering is not.
- **A stay:** an application starts at Considering when it joins the board (its
  star or its pursuit's creation, whichever came first). Every write that
  changes the stage starts a stay in the new one; a write that leaves the
  stage as it was starts nothing. A move that was undone, and its Undo, start
  nothing either ([0080](0080-an-undo-takes-back-a-whole-move.md)).
- **Reached:** an application reached a stage when its record holds a stay
  there, and counts once however often it came back. Every application
  reached Considering. A skipped stage is not reached, and the funnel shows
  it at zero rather than leaving it out. These are the stages the
  application's own page lists as reached (`stages_reached`), so the funnel
  is that list counted over the board.
- **Recorded without history:** an application recorded straight at a later
  stage reached Considering and that stage, never the stages between, which
  the record does not name. Its clock in that stage starts when it was
  recorded; nothing guesses an earlier date.
- **Time in a stage:** for each application, its finished stays in the stage
  added together; the funnel shows the median over applications and how many
  it is over. An application still in the stage gives it no time until it
  leaves, so a long wait now is not cut short and a return does not count
  half a stay.
- **Where applications stop:** an ended application stopped at the last moving
  stage before its latest ending, counted under that ending. A change from one
  ending to another keeps the stage; an application that reopens is open
  again, and stops where it left last if it ends again. This is the board's
  `ended_at_stage`.
- **A week:** a stay counts in the week it began. The week's moves are the
  stays that began in it, so the applications whose moves went into a stage
  are the funnel's `reached` over the same span.
- **Actors:** a move an assistant made counts as one the person made; the week
  says who made it.

The two views show the person's own record and nothing else: no target, no
benchmark, no verdict on how the search is going. The funnel is Insights'
Pipeline tab and names stages only, since Insights lists no roles; the review
names roles, so it is a view of the Pipeline, This week.

## Consequences

- No schema change: the record is read from `favorites`, `pursuits` and the
  stage-changing `pursuit_events` in two queries, for a single person's board.
- An application recorded at Applied the moment it was saved shows a stay of no
  time at Considering. Its median there includes that zero, as it should.
- `tests/test_pipeline_record_db.py` holds each rule through the real routes,
  the funnel and the week over one history among them.

## Alternatives considered

- **A cumulative funnel** (an application at Applied counts as having reached
  Researching and Networking). Researching and Networking are optional, so it
  would report work that was never done.
- **Leave out the first stay of an application recorded past Considering.** A
  live save-and-apply is recorded the same way as an assistant's import, so
  this would drop real applications from the times.
- **Count each return to a stage as another application reaching it.** The
  funnel would grow with indecision, and its numbers would no longer be
  applications.
