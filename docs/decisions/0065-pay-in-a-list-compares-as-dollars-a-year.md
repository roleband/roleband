# 0065: Pay in a list compares as US dollars a year

## Context

A role list shows base salary as the posting states it: in its own currency, by
the year, the month or the hour. The Board's "Base from" and "Base up to", and
the sort by base, need one figure per row. Reading only yearly dollars leaves
every other posting out of any bound. For a person looking outside the US that
is most of the postings that state pay, and nothing on screen says so. Postings
that state no pay, and have no estimate, are left out the same way.

## Decision

- A row compares by the base it shows, as US dollars a year
  (`db/queries/jobs.base_pay`). An hourly or monthly rate counts as a full-time
  year, by the rule of [0018](0018-a-rate-reads-as-a-yearly-base.md). Another
  currency counts at the rough rate in `pay_numbers.USD_PER_UNIT`.
- The compared figure is never shown. The row keeps the employer's own amount,
  currency and period.
- A base that is not known, or is in a currency the table does not hold,
  compares with nothing. It is not assumed to pass a bound or to fail it: while
  a bound is set, the filter column shows how many such roles there are, and one
  checkbox keeps them in the list. The number is counted over the whole Showing
  list, before the other filters, as every number in that column is.
- The agent tools' estimate filter and sort compare in dollars at the same rates.
- The Minimum base in Profile and the pay rules of Top picks stay in their own
  currency and convert nothing. They tell the person that one posting is below
  their number, or drop it, so an approximate rate must not decide them.

## Consequences

- A bound means the same thing for every posting with a known base.
- The rates are a reviewed table, not a feed: the app asks no service for them,
  and a role within a few percent of a bound can fall on the wrong side of it.
- A part-time rate is compared as if it were full-time, as Job detail shows it.
- `docs/pay.md` (A role list's Base column) states the rule and
  `test_api_jobs_sort.py` holds it to the figure the row shows.

## Alternatives considered

- **Keep yearly dollars and say what is left out.** Honest, and it leaves the
  filter of no use outside the US.
- **A currency beside the bound.** The person would have to know which currency
  each posting uses, and postings in the others would still need a rate.
- **Fetch daily rates.** Pay bounds are round numbers a person types, and a few
  percent does not justify a new outside request from every install.
- **Keep roles with no known base in every bounded list.** They can outnumber
  the rest, and a minimum that mostly returns roles with no figure reads as
  broken.
