# 0061: Our posted pay covers the directory, not only named companies

## Context

Our dataset's base for a company, family and band comes from filings, posted
ranges or collected aggregates (`enrich/level_pay.level_bases`). The named
companies (`company_discovery.named_companies`: the built-ins, the catalog and
the discovery list) carry ladders, filings and facts. The directory
(`company_directory.json`) is the larger set of live boards a person can follow
by name. Its slugs are stable and never collide with a named one, and its
companies read the generic ladder.

The posted-range table (`posted_pay.csv`) keeps every stored posting that states
an annual US base, with its title context. Its build reads only named companies,
so a directory company's stated ranges never reach our dataset, and a role there
without a stated range of its own gets no estimate, though other postings at the
same company and level state one. Most of the roles our estimate places but
cannot price with their own family's figure are at directory companies.
`pay_bands.csv` already holds directory companies' ranges where their bands are
mapped.

## Decision

- `posted_pay.csv` keeps the stated ranges of every named and every directory
  company (`company_discovery.posted_pay_companies`). A slug in neither is
  counted out (`company not covered`).
- Nothing else about a directory company's range changes: the title is read at
  use time on the generic ladder, and it prices a level only where it states one
  (`level_pay.posted_title_grades`). A range never places a level.
- Filings, ladders, facts and collected aggregates stay with named companies.

## Consequences

- A directory company whose postings state ranges at a level gets our dataset's
  base there, for each of its roles at that level: a base estimate with no
  total, since no company policy states its bonus.
- Every install of one data version reads the same figures, and a new install is
  priced before its first scan of that company. The figures cover the companies
  in the store the table is built from.
- A directory company the monthly rebuild drops keeps its rows until the next
  build of `posted_pay.csv`, which leaves them out. Its rows price only roles
  already stored under its slug.
- The table and `level_base.csv` grow with the directory's stated ranges, and the
  data change moves the estimate fingerprint, so every job is re-estimated once
  ([pay.md](../pay.md#re-estimating)).
- `backend/tests/test_directory_posted_pay.py` holds these rules: the covered
  set, the build from stored postings, a directory title that states no single
  level pricing nothing, and named figures that do not move.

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
