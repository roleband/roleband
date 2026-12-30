# 0079: Filings outside the posted range yield to it

## Context

A filed figure leads a company's posted range from five filings up
([0075](0075-a-few-filings-yield-to-the-posted-range.md)). A filing states an
offer already made, in the year it was filed, and often for an older pay scale. A
posted range states what the company offers for the level now. Any number of
filings can therefore price a level below the lowest salary the company would
offer for it, or above the highest.

## Decision

- A filed figure outside the posted range gives way to the middle of that range,
  however many filings made it. An end of the range counts as inside.
- The range must rest on three postings or more (`POSTINGS_TO_REFUTE_FILED`) and
  be no older than the filings.
- Inside the range nothing changes: five filings or more lead, fewer do not.

This narrows 0075, which decides by the number of filings alone.

## Consequences

- No filed figure stands where the company's own postings, on enough of them, say
  the level pays something else.
- A figure that moves goes to the middle of the range, so it can move past the
  level above it, whose own figure may still be a filed one.
- The range's ends are medians over the postings, so a level with several ranges
  can refute a figure that one of its postings alone would allow.
- `level_base.csv` changes with the rule, so both are pinned together, and every
  role is re-estimated once ([pay.md](../pay.md#re-estimating)).
- `backend/tests/test_level_pay.py` holds both ends of the range, the number of
  postings and the age of the range.

## Alternatives considered

- **Three postings always lead.** It also replaces filed figures that lie inside
  the range. There the two predict a hidden posting equally well, once a range the
  company repeats is not counted as evidence for itself, so many real offers would
  be dropped for no gain.
- **Postings lead when there are several times as many of them.** A posting and a
  filing do not count the same thing, and it keeps figures below the lowest salary
  posted where the counts are close.
- **Move the filed figure to the nearest end of the range.** The result is neither
  an offer anybody received nor a figure the company calls usual.
