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
- A later year whose postings refuse the range ends it from that year on. Its row
  keeps placing the years before.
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
- Where a new year's postings disagree about a range, none calls it base pay, or
  they give it per level, a refresh writes that year in `ended` on the range's
  newest older row. From then on the range names no level, by a parent company's
  row or a shared bound either, until it is measured again.
- It takes two refusing postings to end a range, as it takes two agreeing ones to
  measure it: one posting's wording ends nothing, and two that later close do not
  hand the range back.
- An end is a cell of the row that was measured, never a row of its own, so nothing
  that reads the tables as prices can count it. `pay_bands` gets it from the
  refresh. `pay_grades` is kept by hand, and its report names the row to end.
- An installed app that knows no `ended` passes over the column
  ([0050](0050-datasets-ship-in-signed-editions-under-local-changes.md)) and reads
  levels and pay as it did before.
- `backend/tests/test_level_date.py` and `test_grade_shared_bound.py` hold the year
  change with a fixed clock.

## Alternatives considered

- **The newest measured year answers for the whole company and family.** The first
  range measured in January would drop every other range of that family, which is
  the same loss one refresh later.
- **Shared bounds stand too.** They keep a few more levels, but most of the wrong
  placements on a revised scale come from them: one grade opens this year at the
  figure another opened at before.
- **A row of the new year with no level in it.** An installed app refuses a whole
  edition over an empty level or one it does not list, and would lose every other
  correction in it. Every reader of prices would also have to know to skip the row.
- **Delete the older row.** Its own year's postings still need it.
- **Stamp last year's rows with the new year.** A row would then claim a year no
  posting anchored it in, and the same work would return every January.
