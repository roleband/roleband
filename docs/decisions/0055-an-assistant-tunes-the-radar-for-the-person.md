# 0055: An assistant tunes the radar for the person, without asking again

## Context

After first setup the radar's filters (the kinds of role, the level span, the
places and the worlds) and the pay floor beside them were the person's alone
to change, in the app ([0045](0045-an-assistant-sets-the-radar-once-at-first-setup.md),
[0037](0037-top-picks-reads-its-own-scope.md)). A person who tells their
assistant "show me Berlin too" or "nothing under 180k" then has to switch to
the app and find the setting, though the assistant knows which setting it is
and the person has already said what they want. Often the person does not
ask for a setting at all: they ask why they do not see staff roles, and the
answer is a change of the level span.

Asking for a yes before each change, as top picks' own scope does, puts a
second question in front of a request the person has just made. People
already let assistants change their calendars and other settings on request,
and on schedules they set up.

## Decision

- **An assistant changes the radar's filters for the person.**
  `radar.filters.patch` (`tracker/agents/operations/radar_filters.py`) adds and
  removes values per filter, moves the level span and sets or clears the pay
  floor (which hides no role: each role's pay is read against it), when the person asked for that change or when the assistant judges a
  change is the way to do what they asked. It asks nothing again. A task the
  person set up, a scheduled one included, may make it too: no `run` is
  refused.
- **It saves as the Settings screen saves.** The change goes through the
  settings save itself (`write_board_scope`): the same normalisation, the same
  re-projection of each role's `in_scope`, the same promotion and the same
  follow-up after the commit, under first setup's lock, so a change and a
  save by hand never interleave; the pay floor's own save takes that lock
  too. Levels are the span between the person's two level markers, as the
  screen sends them, so a level change moves the markers. A Board without
  markers holds the levels it saved, which need not be one span; exact
  levels set them so, take the markers off, and are what the undo of a
  change to such a Board answers.
- **The safety net comes after, not before.** The change names the revision
  it read, a digest of every value it can touch, so a save by hand moves it
  with no stored counter; a change read before is refused, and the assistant
  reads again and makes it on what is there. Every change answers the change
  that puts the values back, and the Activity screen lists each filter before
  and after. A dry run answers the counts for an assistant that wants them
  before deciding.
- **The same switch governs it.** The change sits under `tuning_radar`, which
  the person turns off for every app or for one. Following a company keeps its
  own rules: an agreement a careers site asks for is the person's to give.
- **First setup stays first.** Before the Board has saved filters the change
  is refused, and first setup sets them
  ([0045](0045-an-assistant-sets-the-radar-once-at-first-setup.md)).

## Consequences

- This narrows 0045 and 0037: after first setup an assistant changes the
  Board's filters for the person; top picks' scope keeps its own rules.
- A person who never opens the Settings screen can still see every change in
  Activity and undo it through the assistant or by hand.
- `backend/tests/test_agent_radar_filters.py` holds the save as a save by
  hand, the dry run, the undo, the level markers a later save keeps, the
  revision a save by hand moves, and the refusals.

## Alternatives considered

- **The person approves each change in the chat, after a dry run.** A second
  question in front of a request the person just made; the undo and the
  Activity record cover a change they did not want.
- **The person approves each change in the app.** The person would switch to
  the app to finish what the chat started, which is what this removes.
- **Refuse scheduled tasks.** A schedule the person set up is their request,
  made once ahead of time.
- **A stored revision counter.** Every save path, the Settings screen's
  included, would have to bump it; a digest of the values moves with any of
  them.
