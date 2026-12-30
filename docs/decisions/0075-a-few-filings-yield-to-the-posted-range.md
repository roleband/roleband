# 0075: A few filings yield to the company's posted range

## Context

Our dataset's base for a company, family and level comes from one kind of
evidence, never a mix (`enrich/level_pay.LevelBase.evidence`). A government
filing states the pay offered to one person, in the year it was made. A posted
range is what the company says the level pays now.

Many filings together describe a level well. One or two describe the people in
them: their offer may be years old, in a cheaper city, or under a title that says
more or less than the job. A filed figure that rests on so little can sit far
outside the range the company itself posts for the level, and it makes a lower
level look better paid than the one above it.

## Decision

- Where a key has both, the filed figure answers only when it rests on five
  filings or more (`FILINGS_TO_LEAD_POSTED`). Below that the middle of the posted
  range answers.
- The count is the filings behind the figure: those of the latest year the key has.
- Fewer filings still price a key the company posts no range for, ahead of a
  collected aggregate.
- A posted range needs no count of its own to lead a few filings, and it leads them
  when it is the older of the two.

## Consequences

- The figures that change mostly rise: a filing states the lowest pay offered, a
  posted figure is the middle of a range.
- A ladder can hold filed and posted figures side by side, as before. Moving a key
  from one kind to the other can still leave a step where the higher level reads
  less, only fewer of them.
- `level_base.csv` changes with the rule, so both are pinned together. The rule's
  code is part of the estimate fingerprint, so every role is re-estimated once
  ([pay.md](../pay.md#re-estimating)).
- `backend/tests/test_level_pay.py` holds the limit from both sides.

## Alternatives considered

- **Only a single filing yields.** It leaves the figures that rest on two to four
  filings, which stray from the posted range about as often as one does.
- **A higher limit.** It takes more figures from the filings and removes no more of
  the steps where a higher level reads less.
- **The posted range always leads.** It drops filed figures that rest on many
  offers for ranges that a single posting may state.
- **Whichever has more evidence.** A posting and a filing do not count the same
  thing, so the two numbers do not compare.

The rules are in [pay.md](../pay.md#rolebands-own-estimate).
