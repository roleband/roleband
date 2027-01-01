# 0084: A thin new year joins the one before it

## Context

A company's posted figure for a level read only the newest year it had postings of
(`enrich/level_pay.posted_bases`). That is right once a year is well under way, and
wrong at its start: the first posting of January replaced every posting of the year
before. One posting often states a range other than its level's usual one, for a
dearer city or a wider job, so the price of the level jumped with no change in what
the company pays. The figure also rested on a single posting then, too few to refute
filings ([0079](0079-filings-outside-the-posted-range-yield-to-it.md)), so a filed
figure the company's own range had ruled out led again.

The same happened between the two sources of posted ranges: a single stated posting
of a newer year replaced a measured range that many postings carry, and the reverse.

## Decision

- The posted figure reads the newest year, then goes back a year at a time until five
  postings are behind it (`POSTINGS_TO_LEAVE_OLDER_YEARS`). Each year read counts
  whole, and every posting weighs the same.
- From five postings up a year prices the level alone, so a new pay scale takes over.
- Where the postings split exactly in two, a newest year that holds at least half of
  them decides, for both ends of the range alike: one posting against one is the newer
  one. A newest year with fewer does not, so one posting cannot settle a tie among
  many older ones.
- The two sources hold the same postings, so for each year one of them answers: the
  stated postings where there are any, else the measured ranges. The years are then
  read together.
- A filed figure is held against the range of the postings no older than the filings
  alone, three of them or more (0079), whatever older ones the posted figure is read
  with. Where that range refutes the filings, its own middle prices the level. So last
  year's postings neither refute this year's filings nor shield them, and take no part
  in the figure that replaces them.
- Filings keep reading their latest year alone.

## Consequences

- A level's price follows a real change of scale a little later: at the fifth posting
  that states it, or as soon as the new postings outnumber the old.
- A level with few postings in any year is priced from several years together, so a
  few levels move with the rule and not with new data.
- `level_base.csv` changes with the rule, so both are pinned together, and every role
  is re-estimated once ([pay.md](../pay.md#re-estimating)).
- `backend/tests/test_level_pay.py` holds the limit from both sides, the tie, the two
  sources and the filings a range refutes.

## Alternatives considered

Each was scored on postings held out of a level, against the price the rest of the
new year settles at, with the new year's pay unchanged and moved by up to a tenth.

- **Three postings are enough.** Three or four postings alone miss the settled price by
  more than a tenth up to four times as often as the same postings read with the year
  before.
- **Eight postings.** A little steadier at five to seven, and it holds the old scale
  longer where pay did move.
- **Always two years together.** The steadiest while pay stands still, and it holds
  the old scale for a year after pay moved.
- **The older year weighs only what the new one lacks of five.** It follows a new scale
  sooner, but one new posting then weighs a fifth of the level however many stood
  before it, and it still moves well-evidenced levels.
- **The newest year alone where all years together hold fewer than five.** Most levels
  hold that few, and there a single posting would go on replacing two or three.
- **The same rule for filings.** Offered pay moves every year, so older filings are
  behind as often as a few new ones are off: joining them misses the settled figure
  by more at the median and avoids few large misses. A figure on fewer than five
  filings already yields to a posted range
  ([0075](0075-a-few-filings-yield-to-the-posted-range.md)).

The rules are in [pay.md](../pay.md#rolebands-own-estimate).
