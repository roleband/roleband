# 0035: A moved careers page is followed without asking

## Context

A company that moves its roles to another job board leaves one of two traces
at the address RoleBand reads: the page is gone, or it stays up and lists
nothing. A gone page rang a Coverage notice that offered a board found under
the company's name, and waited for the person to accept it. An empty page rang
a notice of its own on its first empty day. Most empty pages are companies
between openings, so those notices asked the person about something they could
not act on, many times a week, while the rarer real move still waited on them.

## Decision

- An empty careers page never rings. The scan picker still says "lists no
  roles".
- After each full scan, the `board_moves` pass searches for the new page of
  each company the scan read that is followed, scanned automatically and not
  built in, whose page is gone, or has listed nothing for three days after
  listing roles. Gone pages are not searched while one provider answers "no
  such board" for most of its boards (`binding_attention.missing_burst`). A
  company is searched at most once a week, at most ten a run, the longest
  waiting first; one company's failed search does not stop the others. The
  last search of each company still waiting is kept in `app_settings`
  (`board_moves_searched`).
- The search is `board_relocate.find_moved_board`, the one the Coverage notice
  uses. The pass reads the board found and moves the company only when it is
  beyond doubt (`board_relocate.moves_on_its_own`):
  - the company's own careers page names it, and its roles overlap what
    RoleBand read there (`shared_titles`), since a careers page can name a
    parent's or a sister company's board; or
  - it was found under the company's name, and at least five titles are on
    both the board and the company's last listing, half of each. A namesake
    lists a few common titles; a large company's history holds them all.

  A board whose family cannot be read here, or that lists nothing, never moves
  on its own. The title rule of a name guess needs the whole board: a board
  read only in part cannot show that the company's roles are half of it, so its
  titles move nothing, though a role in the same words still can
  ([0036](0036-a-role-in-the-same-words-moves-its-company.md)). A guess that
  another guess matched exactly moves the company no way at all, titles and
  same-words role alike: two equal claims are no answer, and which of them the
  search returns is the order the guesses were tried in. Anything weaker moves
  nothing; a gone page keeps its notice and the suggestion in it.
- The move is the write the person's own answer makes
  (`company_store.record_board_move`): the old binding retires and the new one
  closes nothing until a complete read validates it. The pass does not move a
  company onto a source that needs the person's agreement, nor one whose board
  changed while it was searched. It does not ASK such a source either: a board
  route answers with a company's listing, so a pass nobody started leaves a
  source read at its user's direction alone until they choose it
  (`source_policy.may_ask_board`).
- `board_moves_enabled` switches the pass off.

## Consequences

- The person hears nothing when a company moves and the evidence is strong:
  the company's roles appear from the new board at the next scan (the person's
  own answer starts a scan at once; the pass leaves it to the schedule), the
  old board's postings close by the ordinary rule once the new one is read in
  full, and a role listed again is judged against its old posting as a
  repost: the detector reads an old posting no board has listed since the
  move as gone, though it is still open then. The pair links on its own when
  it passes the ordinary scoring rules, which keeps the role's history.
- A search probes each name guess on every family keyed by a name, one at a
  time on each family's scan pace, and reads a board that answers in full up
  to a limit; which families, and how a board read in part is treated, are in
  [architecture](../architecture.md#changing-a-companys-source). A scan of
  one company searches at most that company.
- A wrong quiet move would show another company's roles under this one. The
  rules above are what guard against it; `tests/test_board_moves.py` holds the
  namesake with common titles, the big namesake board and the sister
  company's board as cases that must not move.
- A company with fewer than five roles moves on titles alone only when its
  own careers page names the new board. Where titles fall short, one of its
  open roles listed on the found board in the same words moves it
  ([0036](0036-a-role-in-the-same-words-moves-its-company.md)).
- Postings an empty page holds stay as last seen until the company lists roles
  again or moves. Nothing closes them on time alone: a company that pauses
  hiring cannot be told from one that stopped.

## Alternatives considered

- **Ask the person's assistant to judge each move.** The finder's evidence is
  already decisive for the moves worth making; a model would add a dependency
  for the cases where it is not, which stay with the person.
- **Search on every run.** A company not hiring for months would be probed
  daily for nothing.
- **Keep the empty-page notice and only add the search.** The notice would
  still ring for every company between openings.
