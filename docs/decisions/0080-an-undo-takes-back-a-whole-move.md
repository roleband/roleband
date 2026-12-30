# 0080: An Undo takes back a whole move

## Context

A stage move does more than change the stage. The move that applies sends the
role's CV and letter and ticks its CV step; the first move into Researching adds
that step, and a first move to Applied puts the role past it; a move into
Interviewing adds the round; and any move on a role outside the pipeline saves
it. The dashboard offers Undo on every move for a few seconds, for the drag that
slipped and the wrong line in a menu.

An Undo made of the opposite writes, one per effect, can stop between two of
them and leave a role applied to with its CV not sent. It is also a move: the
role's days in its stage start over, Insights counts an application that was
never sent, and This week lists two moves nobody made. The person expects none
of that. Undone means it did not happen.

## Decision

- **A move is one write, its interview included.** `PUT /api/jobs/{id}/pursuit`
  takes the round a move into Interviewing adds (`interview`), so both land or
  neither does.
- **The engine keeps what each move did**, on the move's own `pursuit_events` row
  (`detail.did`): the star it gave, the submission it made, the step it ticked,
  the CV step it added or went past, the round it added, the reminders the role
  had. The write answers the move's id (`move_id`), null when it moved nothing.
- **Undo names the move and nothing else**
  (`POST /api/jobs/{id}/pursuit/moves/{move_id}/undo`). One transaction, under
  the role's lock, takes back all of it or changes nothing.
- **Undone, a move never happened.** The Undo is an `undone` event whose
  `detail.undoes` names the events of the move. Every reader of the record leaves
  out both (`db.models.undone`): the board's clocks, the stages reached, the last
  contact, the funnel, the week. History alone lists them, since it tells what
  was done. A reminder the move retracted comes back as the person left it, read
  or dismissed, so an Undo rings nothing; the Undo of a removal
  ([0062](0062-a-role-leaves-the-pipeline-and-keeps-its-record.md)) does the same.
- **A pursuit only the move made goes with it.** Top picks, duplicates, alerts
  and the person's interests all take a role with a pursuit for one the person
  pursued. The row is deleted when nothing else is on it: no event but the move's
  and no row in any table that hangs from a pursuit. Every writer of such a table
  takes the role's lock, an offer's included, and the Undo locks the row before it
  looks, so nothing being saved is lost with it. The role's next pursuit goes on
  from the last one's revision, so an assistant that read the one before is
  refused rather than writing over what it did not see.
- **What someone changed since is theirs.** A step ticked by hand, reworded,
  given a day or deleted, a CV kept, a send taken back in the reader, a round
  edited or proposed on: each stays as they left it, and the rest is undone. A CV
  step that stays keeps its mark, so the role is not given a second. A role the
  move saved stays saved, at Considering, once anything was put on it: taken out,
  it would hide what they wrote. The move keeps a digest of what the role held,
  and the Undo compares contents, never times: a save that began before the move
  and waited for it lands after it with an earlier date.
- **An Undo never takes back more than its move.** A role that moved again, or
  left the pipeline, since that move is refused (`moved-since`) and stays where
  it is; a later move that was itself undone, or a removal that was, does not
  count. A role that holds a newer draft of a kind the move sent is refused
  (`draft-held`), since the sent one would have nowhere to go.
- **Sent twice, it is one Undo.** The second answers the role as it is and
  changes nothing, so a press repeated, or tried again after its answer was lost,
  is safe. Only where the move's own pursuit went with it and the role has begun
  another is the move no longer known, and the second refused. The
  dashboard leaves Undo to press again when one failed, unless the role has moved
  on.
- **Moving a role back by hand is a move.** It is recorded as one, and what the
  first move did stands: a role applied to and moved back to Researching keeps
  what it sent and stays past the CV step.

## Consequences

- No schema change. An event written before `detail.did` has nothing to undo by,
  and is refused as not found (`move-not-found`); no page offers it.
- A new effect of a move is added to `MoveDid` and to `undo_move`, which stand
  together, and to no screen.
- A reader of `pursuit_events` that asks where a role stood uses
  `stage_changes()`, or leaves out `undone()` itself.
- An assistant's move is kept the same way. No agent operation undoes one.
- `backend/tests/test_move_undo_db.py` compares all the app shows of a role
  before a move and after its Undo, from each kind of start, and holds the
  refusals, what stays, an Undo that fails part way and two at once.
  `ApplicationsScreen.test.tsx` and `usePostingPipeline.test.tsx` hold what the
  dashboard says and offers.

## Alternatives considered

- **Opposite writes from the dashboard, one per effect.** Each new effect needs
  its own hand-back and its own repair when a later one fails, and no order of
  them is safe from a stop in between.
- **Delete the move's event.** The record would need no rule for an undone move,
  but a role's `pursuit_events` only grow: what was done stays told.
- **Keep the empty pursuit and teach every reader to skip it.** Each place that
  asks whether a role is pursued would need the rule, and the next one written
  would lack it.
- **Restore a copy of the role taken before the move.** Notes, comments and
  steps written since would go with it.
- **Undo a later move along with the one named.** The person sees one move named
  on the message they press.
