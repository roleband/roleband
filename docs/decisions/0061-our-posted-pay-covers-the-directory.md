# 0061: Our posted pay covers the directory, not only named companies

## Context

Our dataset's base for a company, family and level comes from filings, posted
ranges or collected aggregates (`enrich/level_pay.level_bases`). The named
companies (`company_discovery.named_companies`: the built-ins, the catalog and
the discovery list) carry ladders, filings and facts. The directory
(`company_directory.json`) is the larger set of live boards a person can follow
by name. Its slugs never collide with a named one, and its companies read the
generic ladder.

The posted-range table (`posted_pay.csv`) keeps stored postings that state an
annual US base, with their title context, for the companies its build is given.
A role whose posting states no range of its own reads our dataset's base, and
other postings at the same company and level often state one. Most of the roles
our estimate places but cannot price with their own family's figure are at
directory companies. `pay_bands.csv` holds directory companies' ranges where
their levels are mapped.

## Decision

- `posted_pay.csv` keeps the stated ranges of every named and every directory
  company (`company_discovery.posted_pay_companies`). A slug in neither is
  counted out (`company not covered`).
- Nothing else about a directory company's range changes: the title is read at
  use time on the generic ladder, and it prices a level only where it states one
  (`level_pay.posted_title_grades`). A range never places a level.
- Filings, ladders, pay policy facts and collected aggregates stay with named
  companies. Who a company is covers the directory too
  ([0073](0073-company-facts-cover-the-directory.md)).
- A directory slug names one board for good: a rebuild keeps each board's
  earlier slug, unless a recommended or already collected company now uses it,
  and never gives a slug, a retired board's included, to another directory board
  (`company_directory.json`'s `retired` list). Pay keyed by slug across
  releases then always belongs to the employer that posted it.

## Consequences

- A directory company whose postings state ranges at a level gets our dataset's
  base there, for each of its roles at that level: a base estimate with no
  total, since no company policy states its bonus.
- Every install of one data version reads the same figures, and a new install is
  priced before its first scan of that company. The figures cover the companies
  in the store the table is built from.
- A directory company the monthly rebuild drops keeps its rows until the next
  build of `posted_pay.csv`, which leaves them out. Its slug is never another
  board's, so its rows price only its own roles already stored under it.
- The table and `level_base.csv` grow with the directory's stated ranges, and the
  data change moves the estimate fingerprint, so every role is re-estimated once
  ([pay.md](../pay.md#re-estimating)).
- `backend/tests/test_directory_posted_pay.py` holds these rules: the covered
  set, the build from stored postings, a directory title that states no single
  level pricing nothing, and named figures that do not move;
  `backend/tests/test_discover_board_tokens.py` holds the slug staying with its
  board.

## Alternatives considered

- **A provider that prices from the person's own stored postings.** It would
  cover exactly the companies each person follows and stay current with their
  scans, but two installs of one version would show different figures, a new
  install would show none, and the posted-range rules would run twice, once in
  the build and once at use time.
- **Filings for directory companies.** A filing names an employer, not a board;
  matching thousands of employer names to directory slugs makes a wrong match
  that no check sees. Not without per-company identity evidence.
- **Keep the named scope.** Leaves most roles without their own family's figure.

The rules are in [pay.md](../pay.md#rolebands-own-estimate).
