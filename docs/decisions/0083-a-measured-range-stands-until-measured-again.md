# 0083: A measured range stands until it is measured again

## Context

A posting whose title names no level is placed by its stated base range, looked up
in the ranges measured for its company and family. Each measured row carries the
year of the postings that anchored it, because companies revise their ranges. Read
only in its own year, every row stops answering on 1 January, and the new year's
rows need postings that do not exist yet: no new posting could be placed by its
range, nor its page read for one, until the tables were measured again.

## Decision

- A measured range places a posting of its own year or any later one, until that
  same range is measured again. The newest row up to the posting's year answers.
- It never places a posting of an earlier year.
- Ranges stand one by one. A new year's row replaces the older row of the same
  range and leaves the company's others standing.
- Only the exact range stands. A range that shares one bound with a measured one
  (`pay_grades.REVISED_BOUND`) is read against the posting's own year alone.

## Consequences

- A company that keeps its ranges keeps its levels across the year. One that
  revises them posts figures that match almost no older row, so its postings read
  no level from pay until the new ranges are measured.
- A revised range can land exactly on the older range of another grade and be
  placed there. Raising every committed range by what a company gives in a year
  makes that rare, and the new year's own row corrects it.
- Postings placed by a shared bound wait for the new year's measurement.
- A refresh measures one year and can only leave a range out of it. Where a new
  year's postings disagree about a range, none calls it base pay, or they give it
  per level, no row is written for that year and the older row goes on answering.
  Ending it there needs a row that says a range names no level, which the tables
  cannot hold.
- `backend/tests/test_level_date.py` and `test_grade_shared_bound.py` hold the year
  change with a fixed clock.

## Alternatives considered

- **The newest measured year answers for the whole company and family.** The first
  range measured in January would drop every other range of that family, which is
  the same loss one refresh later.
- **Shared bounds stand too.** They keep a few more levels, but most of the wrong
  placements on a revised scale come from them: one grade opens this year at the
  figure another opened at before.
- **Stamp last year's rows with the new year.** A row would then claim a year no
  posting anchored it in, and the same work would return every January.
