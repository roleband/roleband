# 0045: An assistant sets the radar once, at first setup, on the person's yes

## Context

A new install asks the person for seven answers before the Board has anything
to show: the career track, the level, the places, the discipline, the world, a
pay floor and the companies to read. The walk asks them one screen at a time.
Many people would rather say what they are looking for in their own words, and
their assistant is good at turning a sentence into those answers. The same
chat can then go on to set up top picks without asking any of it again.

Until now an assistant never changed the Board's filters: it reads the radar,
and top picks reads a scope of its own
([0037](0037-top-picks-reads-its-own-scope.md)), so widening what the
assistant reads never rewrites what the person browses. Setting up the radar
in a chat means the assistant writes the Board's filters, the pay floor, the
companies followed and the first scan, which that rule rules out.

## Decision

- **First setup in a chat writes the Board once.** `radar.draft.patch` saves
  each answer as the person gives it into one draft
  (`tracker/scope/first_setup.py`), apart from the Board. `radar.start` writes
  the Board's filters and the pay floor from it as the walk's Start does,
  follows the companies the person named and the set they chose, and asks for
  the first scan, in one commit. The assistant shows the radar as a table in
  the chat first, and starts only after the person's yes. The start names the
  revision of the draft it showed, and the engine refuses it when the draft
  has changed since, so a radar nobody saw is never started.
- **The engine holds the "once".** Every first setup write answers
  `setup_finished` once the Board has saved filters, however they were saved:
  by `radar.start`, by the walk, or by the person editing the Board later. The
  test is the app's own test for an install still in setup
  (`scope_configured`), so the assistant's way in closes exactly when the
  hand-made one does. The check and every Board save take one lock, so two
  chats, or a chat and the walk, never both start. A call that names a
  routine run answers `needs_the_person`: a scheduled task never sets up a
  radar.
- **No new switch.** The writes sit under the groups that already govern them:
  the draft and the start under `tuning_radar`, the companies they follow
  under the rules of `controlling_collection`: with that group off, a start
  that would follow a company is refused. Every agreement a company or a
  set needs is shown to the person word for word and sent back only after
  their yes.
- **The draft carries forward to top picks.** What the person said that
  belongs to a later top picks step is kept in their words, and
  `picks.status` hands it over in `known.first_setup`.

## Consequences

- This narrows 0037: after first setup, an assistant still never changes the
  Board's filters. Every later change to them is the person's, in the app.
- The draft outlives the start, so the app can show what was set and from
  where, and a draft left half answered is where the walk by hand opens.
- `backend/tests/test_agent_first_setup.py` holds the draft, the lock (both
  ways in, and the routine run), the Board the start writes against the walk's,
  the agreements and the hand-over to top picks.

## Alternatives considered

- **The assistant fills in the walk, and the person presses Start in the
  app.** The person would switch to the app to finish what the chat started,
  and nothing would follow the chat's own "yes".
- **A lock kept by the skill alone.** The rule would hold only as long as each
  assistant followed its instructions; an engine refusal holds for every
  assistant and every version of the skill.
- **A switch of its own for first setup.** One more choice for the person, for
  a write that happens once and is approved in the chat.
