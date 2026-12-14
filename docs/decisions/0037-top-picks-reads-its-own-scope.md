# 0037: Top picks reads its own scope, apart from the Board's filters

## Context

The Board and top picks answer different questions. The Board is what the
person browses, and people keep it narrow. Top picks is a search net for the
few roles worth an interruption, chosen by the person's assistant
([0028](0028-an-assistant-chooses-the-top-picks.md)), and during setup the
person often says they would take roles the Board hides: a lower level above
some pay, another kind of role, another city. One set of filters cannot serve
both: widening it for the assistant widens what the person browses, and
keeping it narrow hides those roles from the assistant. Before the person
changes a filter, the assistant also has to say how many roles it hides.

## Decision

- **Top picks has its own scope** (`tracker/picks/scope.py`): roles of each
  kind, levels, whether a role with no stated level passes, places and their
  excepted places, domains, and work modes. The feed, the trial, the samples,
  the volume and the Top picks list the person reads (with its facets) read it;
  the Board's filters never narrow it, and changing it never changes the Board.
  A pick is made in the scope's net, so the list that shows the picks reads
  that net: the Board's filters cannot hide a pick from the person it was
  chosen for.
- **It starts as the Board's.** Until top picks first writes (`brief.patch`,
  `picks.begin`, `picks.scope.patch`) the scope reads as the Board's, live. That
  write stores a copy of the Board's scope as it stands, so nothing changes for
  anyone the day the scope appears, and from then on the two are independent.
  Removing the setup (`DELETE /api/picks/setup`) drops that copy with the
  brief: the scope follows the Board again, and a setup after it copies the
  Board as it stands then, which is what a first copy means. The dropped
  revision stays as a floor, so a revision a caller read never comes to name
  another scope.
- **Shared, not copied:** followed and hidden companies, Not for me, and the
  learned per-company exclusions. The scope narrows within what RoleBand scans.
  The Board's pay floor is the Board's alone; pay belongs to the brief's rules.
- **Only the person changes it**, as values added and removed
  (`picks.scope.patch`, action group `tuning_radar`), after a dry run that
  answers the counts. A call that names a routine run answers
  `needs_the_person`. Each change answers the change that puts its values
  back, and the Activity screen lists the values before and after. Undoing a
  scope's first change restores its values but leaves it a stored copy: it
  does not follow the Board again.
  The person makes the same change in the app's Top picks settings
  (`PATCH /api/picks/scope`), with the same dry run, refusals and undo. That
  route is the app's, like its other Top picks routes: the assistant's switches
  do not gate it and Activity lists nothing for it, since the person sees the
  change where they made it.
- **The engine counts; the assistant presents.** `picks.preflight` compares
  the brief with the scope, the followed companies and the open roles, and
  answers typed issues with exact counts and ready dry-run fixes. A scope that
  differs from the Board is a note, never an issue.

## Consequences

- A person can keep a narrow Board and let the assistant read a wider net, or
  the reverse.
- Collection for the two scopes is governed by
  [0046](0046-collect-for-the-board-and-top-picks.md).
- Within the Board, counts equal `opportunities.search` with the same filters
  when the brief has no checked rule and no open role shares a duplicate stack
  or a closed case: the counts leave out what checked rules rule out, count a
  stack once and skip a closed case, and the search does none of these. Counts
  beyond the Board have no Board search to equal.
- `backend/tests/test_picks_scope.py` holds the copy, the independence both
  ways, the pick the Board's filters would hide, the dry run, the refusals, the
  undo and what a removal takes;
  `backend/tests/test_picks_preflight.py` holds the issues and their counts.

## Alternatives considered

- **Let the assistant change the Board's filters.** One set of filters, and
  the assistant changes what the person browses to widen its own reading. The
  person set the Board for browsing; the assistant would rewrite it for a
  different purpose.
- **A scope that starts empty.** Each person would have to set it up before any
  pick, and an existing setup would read nothing until they did. Copying the
  Board keeps every feed as it was.
