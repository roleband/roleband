# 0073: Our company facts cover the directory, not only named companies

## Context

`company_identity.csv` says who a company is: its site, headquarters, size,
founding year and listing. It held the named companies only
(`company_discovery.named_companies`), so a company a person followed from the
directory (`company_directory.json`) opened on an empty profile. A slug in the
directory names one board for good
([0061](0061-our-posted-pay-covers-the-directory.md)), so a fact keyed by it
stays with its employer across releases.

Some facts can be wrong without anything looking wrong: a namesake's website, a
registered office taken for a headquarters, a customer count taken for a
headcount.

## Decision

- `company_identity.csv` holds rows for directory companies beside the named
  ones, in the same columns. `companies.csv` does not: it lists the companies
  whose levels the model knows, and changing it re-levels stored postings.
- A directory row comes from the employer's own words, on its site or in its
  postings, and its `basis` is `employer_published`. A cell nobody states stays
  empty.
- An address that may be only a legal one (a registered office, a page's
  structured data) is a headquarters only where the company also has jobs, or
  says it is, in that city.
- A website is the company's main address, not the regional or app host a visitor
  is sent on to. A size class in a page's structured data is not a headcount.
- A directory row leaves `display_name` empty: the directory owns the name.
- The seeder reads what our dataset last claimed for the whole roster in one
  query (`profiles.store.latest_by_source`), so rows for thousands of companies
  do not add a query each to every start.
- An emptied cell or a removed row withdraws its fact: the seeder claims it empty,
  since a claim is only ever replaced by a newer one. The name stays, and so does a
  field the blueprint states.

## Consequences

- A followed directory company shows its site, headquarters, size and founding
  year where its employer states them.
- The facts age. `profiles/sources.FIELD_TTL_DAYS` marks a stale claim, and
  `as_of` says when a row was read.
- A directory company the monthly rebuild drops loses its row, and with it these
  facts on the profile of a person who still follows it.
- `scripts.atlas_completeness` keeps measuring the named companies only.
- `backend/tests/test_directory_identity.py` holds these rules.

## Alternatives considered

- **A second file for the directory.** The same columns, read by the same
  seeder: two statements of one table that could drift apart.
- **Reading a company's site when a person follows it.** Always current, but it
  sends a request to the employer's site from every install, and two installs
  would show different facts.
