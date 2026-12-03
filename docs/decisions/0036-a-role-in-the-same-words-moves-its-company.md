# 0036: A role listed again in the same words moves its company

## Context

[0035](0035-a-moved-careers-page-is-followed-without-asking.md) moves a company
to a board found under its name only when at least five titles are on both
the board and the company's last listing. A title count cannot tell a small
company from a namesake: four titles, all of both sides, are still too few.
So a company with a handful of roles stayed where it was, its old postings
held as last seen, unless its own careers page named the new board. Titles are
weak evidence; the roles themselves are not. A company moving its careers page
pastes the same text into the new one, and a namesake with the same title
writes its own.

## Decision

- Where the titles fall short, the `board_moves` pass reads the found board's
  roles with their descriptions (`workflows.moved_roles`), the way a scan reads
  a board, storing nothing. A role whose title is one the company left open is
  scored against that posting by duplicate detection's own rule
  (`lineage.detect.pair_candidate`, `lineage.score.score_pair`), past its gates
  on family, level band and places.
- A role is the company's when the scorer links the pair on its own, the
  titles are the same, and the descriptions share at least half of their words
  (`MIN_WORD_OVERLAP`). One such role moves the company, by the same write as
  any other move.
- This applies to a board the company's own careers page names and to one
  found under its name, never to an address the person typed (their word
  already decides).
- A board that cannot be read, a source policy that refuses it, and an
  embedding model not provisioned yet give no roles: the move then rests on
  the titles as in 0035.

## Consequences

- A small company that moved its careers page is followed without asking
  once one of its open roles is on the new board in the same words. Its
  relisted roles then link to their old postings as reposts.
- Postings from different companies with the same title share far less than
  half their words, so a namesake, a sister company with its own text, or a
  recruiter's rewrite does not move a company. Text two companies both paste
  is the exception: a recruiter's or a group's shared posting under a matching
  name, title, level and city, read where the company's own careers page does
  not name the board, moves it to the other's board: the wrong quiet move of
  [0035](0035-a-moved-careers-page-is-followed-without-asking.md), which the
  person corrects by typing the company's address. A company that rewrote every
  role on its new board does not move on this evidence either; the person can
  still accept the suggestion where one is shown.
- Pay is not compared: the found board's stated bands are not read into the
  pair.
- Each search may read one found board in full (at most 500 roles, 90 seconds)
  and embed the few roles whose titles match. `tests/test_moved_roles.py`
  holds the pasted role, the namesake in its own words, the same text under
  another title, level or city, a pair the scorer leaves for review, and an
  unreadable board or missing model as cases that must not move.

## Alternatives considered

- **Lower the title bar for small companies.** Two or three common titles
  are exactly what a namesake shares.
- **Compare descriptions by words alone.** It ignores the gates duplicate
  detection already applies (level, place, title grade) and would be a second
  rule for one question.
- **Ask the person's assistant.** The text match is decisive where it holds;
  where it does not, the person still sees the suggestion.
