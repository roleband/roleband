# 0036: Top picks reads its own scope, apart from the Board's filters

## Context

Top picks judged only the roles the Board shows ([0028](0028-an-assistant-chooses-the-top-picks.md)),
so the Board's filters decided what the assistant ever read. The two answer
different questions. The Board is what the person browses, and people keep it
narrow. Top picks is a search net for the few roles worth an interruption, and
during setup the person often says they would take roles the Board hides: a
lower level above some pay, another kind of role, another city. The assistant
could see the filters but not change them or say how many roles each hid, and
changing the Board to widen the net would change what the person browses.

## Decision

- **Top picks has its own scope** (`tracker/picks/scope.py`): roles of each
  kind, levels, whether a role with no stated level passes, places and their
  excepted places, domains, and work modes. The feed, the trial, the samples and
  the volume read it; the Board's filters never narrow it, and changing it never
  changes the Board.
- **It starts as the Board's.** Until top picks first writes (`brief.patch`,
  `picks.begin`, `picks.scope.patch`) the scope reads as the Board's, live. That
  write stores a copy of the Board's scope as it stands, so nothing changes for
  anyone the day the scope appears, and from then on the two are independent.
- **Shared, not copied:** followed and hidden companies, Not for me, and the
  learned per-company exclusions. The scope narrows within what RoleBand scans.
  The Board's pay floor is the Board's alone; pay belongs to the brief's rules.
- **Only the person changes it**, as values added and removed
  (`picks.scope.patch`, action group `tuning_radar`), after a dry run that
  answers the counts. A call that names a routine run answers
  `needs_the_person`. Each change answers the change that undoes it, and the
  Activity screen lists the values before and after.
- **The engine counts; the assistant presents.** `picks.preflight` compares
  the brief with the scope, the followed companies and the open roles, and
  answers typed issues with exact counts and ready dry-run fixes. A scope that
  differs from the Board is a note, never an issue.

## Consequences

- A person can keep a narrow Board and let the assistant read a wider net, or
  the reverse.
- A scan keeps as a role only what the Board's scope admits; the rest stays in
  the posting inventory. A scope wider than the Board therefore reaches only
  the roles RoleBand holds, and `not_collected` counts the inventory postings
  it would admit beside them. Collecting for both scopes is the next change.
- Counts within the Board equal `opportunities.search` with the same filters;
  counts beyond it have no Board search to equal.
- `backend/tests/test_picks_scope.py` holds the copy, the independence both
  ways, the dry run, the refusals and the undo;
  `backend/tests/test_picks_preflight.py` holds the issues and their counts.

## Alternatives considered

- **Let the assistant change the Board's filters.** One set of filters, and
  the assistant changes what the person browses to widen its own reading. The
  person set the Board for browsing; the assistant would rewrite it for a
  different purpose.
- **A scope that starts empty.** Each person would have to set it up before any
  pick, and an existing setup would read nothing until they did. Copying the
  Board keeps every feed as it was.
