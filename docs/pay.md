# Pay

How RoleBand turns a posting plus its own dataset into base, bonus, equity and
total figures, what each figure means, and where each rule and seed lives.
Paths are under `backend/tracker/` unless written in full. Who writes each pay
column, and what clears it, is in [field-authority.md](field-authority.md). A
plugin can supply per-level pay instead of RoleBand's dataset; how a plugin
publishes rows is in [plugins.md](plugins.md).

## Three layers

| Layer | Stored in | Built by | Meaning |
|---|---|---|---|
| Stated pay | `jobs.disclosed_*` | connectors, the text pass, the posting page | The band the posting itself states. A fact about this posting. |
| Estimate | `job_comp_estimate` (one row per source), copied to `jobs.comp_*` | `enrich/comp.py` | What this company pays at this level and family. Never a fact about this posting. |
| Package | not stored; built per request | `analytics/comp_package.build_job_package`, called by `api/routers/jobs.py` | Base, bonus, equity and total for the job detail, each marked `stated` or `estimated`. |

A component is `stated` only when the posting stated it. Everything else is
`estimated`, and the package says which estimator produced it.

## Reading stated pay

All of this lives in `pay_disclosure.py`, `pay_period.py` and `pay_numbers.py`,
and only reports what the posting literally says.

- **Basis** (`base`, `total`, `unclear`): `derive_pay_basis` reads the window
  `basis_context` returns around the band: its paragraph plus a pad each
  side, capped in length. Every writer then passes the basis through
  `settle_band`: an `unclear` band becomes base or total when the posting
  defines its bands per kind of role (sales reads total), or base when its
  paragraph calls the band a salary. Last, a band whose pay country is the US
  or Canada (`BASE_BY_CONVENTION_COUNTRIES`,
  [0005](decisions/0005-unmarked-range-is-base-pay.md)) is base when the role does not sell
  (`taxonomy/roles.sells` is false): a posting there conventionally prints its
  base salary as the one figure under a bare label. It stays `unclear` when the posting describes an employee
  election, or its paragraph says the range includes more or calls it total,
  cash or on-target pay. An explicit statement that this position's
  annual salary range is displayed below may cross the benefits paragraph to
  one labelled pay range; multiple ranges, conditional definitions and inclusive
  compensation wording leave that reference unresolved.
  "Base pay ranges" in the plural names the amounts its own sentence goes on to
  give, a line per zone or place among them; in a sentence about pay policy ("We
  review our base salary ranges yearly") it says nothing of the band.
- **Period** (`year`, `month`, `hour`, `unclear`): size decides first, words
  second, and only words next to the amount count (`decide_period`). In US
  dollars a yearly amount sits in 10,000..5,000,000, monthly in 1,000..30,000,
  hourly in 7..1,000; other currencies are sized through
  `pay_numbers.USD_PER_UNIT`, never converted for display. An amount only a
  year can hold is yearly whatever word sits beside it: no one is paid
  $150,000 an hour or a month. Where the size fits more than one period, a word
  that contradicts it gives `unclear`: shown with no unit, never split, never
  counted. "Annual salary: $25,000 - $30,000 with monthly pay" is yearly: a
  "monthly pay" that "with" adds to the amount, or that follows an amount called
  annual pay, says how often it is paid, where the size can be a year's.
  A range stated over several years ("2 YEAR" on Ashby) is divided to
  one year; one stored whole and `unclear` is divided by the `pay_periods`
  pass, by the count its quote names ("per 2 years"), when that share can be
  a year's pay; a smaller one ($600-$800 per 2 years) stays whole and
  `unclear`. Every reader of a stored
  period goes through `effective_period`, which shows a stored `unclear` as
  `unclear` whatever its size: only the pass, reading its quote and text,
  makes it a year.
- **Amounts** are exact to the cent, from the reader to the column
  (`numeric`), and are never cut or rounded on the way: "$30.91 - $54.18 an
  hour" is stored as those two figures. `pay_numbers.exact` makes every one, in
  decimal, so "$64.1K" is 64,100. A whole amount reads back as an integer
  (`db.models.PayAmount`); SQL written by hand names that type for these two
  columns (`text(...).columns(...)`). A rate becomes a year through
  `pay_numbers.per_year`, rounded once, at the end. What compares yearly
  salaries with each other (the pay table, posted pay, the measured grades)
  reads them in whole units.
- **How money is written** is defined once, in `pay_numbers`: the thousands
  marks (comma, dot, space, apostrophe: "150,000", "60.000", "66 000",
  "120'000"), the signs before or after an amount ("€60.000", "66 000€",
  "250 000 zł"), the country before a dollar ("CA$", "AU$", in capitals, so "a
  $150,000 salary" is no Australian one) and the codes. Every band pattern and
  the prefilter are built from it. A retirement plan after an amount is no
  thousands group of it: "$24 401(k) match" states 24. A bare "$" is US dollars unless a code sits
  beside it or in its label: "$140,000 - $160,000 (CAD)", "Pay range (CAD):
  $140,000". A posting's country never decides: most Canadian postings with a
  bare "$" are US and Canada roles paid in US dollars.
- **Bounds**: a band is two amounts in one currency, and its code or symbol
  may sit on either amount or both ("USD $160,200.00 - USD $425,000.00").
  A k written once on the high amount scales a bare low under a thousand
  ("$245-$280K"); a band may name its bounds minimum and maximum ("Salary
  Min: $120,000  Salary Max: $160,000").
  Two currencies are two figures, never one band. An amount with a broken
  comma group ("$290,00", "$215,0000") is a typo and bounds nothing, so the
  next stated band is read instead.
- **On-target earnings** make a band total only where the name is that band's:
  the nearest figure to it, in whatever spelling. "Base salary range: $150,000 -
  $190,000. OTE range: $300,000 - $380,000" states a base and another figure,
  and "not eligible for OTE" names nothing. A year is no figure: "This is the
  2026 OTE range" names the band. Four digits with a currency, a period or "gross"
  beside them, or joined to an amount as a range, are an amount.
- **A sum of parts** listed right after an amount makes it total: "$100k - $500k
  including base and variable compensation". The parts of the package, or of another
  amount, say nothing about it.
- **A salary field** (Ashby) is base pay unless the employer's words around it
  say more, because sellers' on-target earnings are entered there too:
  `basis_of_field` reads the amount's label and its tier's title, then the tier's
  note (a "50/50 split" is one), then the posting's text, and the first that speaks
  decides. A name belongs to the amount beside it: "$120K OTE - Base $80K" calls
  $80K base. In the text it stays on its line where the next line opens with another
  amount: "$260k - $320k OTE" over "$130k - $160k base" states an on-target figure
  and a base. Names that contradict each other, tiers that disagree, a sum with no
  parts named ("Total Cash") and a band that runs from base up to on-target pay are
  `unclear`, and the stored quote then says "Base pay or total compensation", so the
  convention for an unmarked range does not settle it. The dataset builds
  (`scripts.build_posted_pay`, `scripts.build_pay_observations`,
  `scripts.bench_level_bands pay-bands`) ask the same of the stored words
  (`posted_pay.said_base`), without the quote our reader wrote. They take an amount in
  a salary field that nobody names for base only where the role does not sell
  ([0005](decisions/0005-unmarked-range-is-base-pay.md)); a range read from text alone
  stays base unless its text calls it more. Nor do they take a range the posting
  gives for another of its levels (`is_another_levels_range`): "I4 $124,500 -
  $183,000" beside "I5 $148,200 - $218,000" does not say what a "Staff Product
  Designer" is paid, while "Staff Engineer: $184,000 - $254,000" does. A posting whose
  rung is printed keeps its range, since the lowest of each is read.
- **One amount**: a figure the posting states once ("The base salary for this
  role is $150,000 per year", "Base Salary: $200,000", "$75,000 Annual
  Salary") bounds the band at that figure both ends, and every reader shows
  it as the one figure it is. One amount is the weaker statement, so it is
  read only where no range is, and only where the posting itself says it is
  pay: the pay label sits inside the match, and `_figure_states_pay` refuses
  money the label hands off to ("Competitive salary plus a $10,000 signing
  bonus"), a figure called other money straight after it ("$5,000 relocation
  stipend"), an open bound before or after the amount ("up to $70,000",
  "$120,000 minimum", "$110,000+"), and any figure with a second amount in its
  own statement, which is a range this module failed to read.
- **Several bands, one per place**: `extract_grounded_band` takes the band
  whose label names the posting's first city or metro (`enrich/classify.first_place`)
  when exactly one does, else the first stated. A connector knows no place, so a reader
  that scans a shared source's prose for every tenant (`detail/eightfold.one_band`)
  states a band only when the posting prints one range, and leaves a posting
  with a range per place to the text pass.
- **Bonus percentage**: `derive_bonus_pct` reads "+ 25% bonus target" and
  similar around the band, only when the basis is `base`, and drops anything
  above 60%. Writers read it in `settle_band`, after the basis is settled, so a
  band only its salary wording makes base keeps the target its paragraph
  states. A connector's own read of its pay block stands over the stored
  text's.
- **Pay section**: `connectors/detail/base.promote_section` carves the pay
  sentence into its own section and grows the cut to sentence bounds, so the
  body never holds half a statement.
- Changing how a band is read means bumping `PAY_PARSER_VERSION`; the text
  pass then re-reads the bands it wrote, a capped number per run. Where the
  posting did not change since its last read, a band that re-read changes is
  rewritten without a `changed` event: the reader moved, not the posting, so no
  saved role is told its pay moved. A posting whose text or first place also
  changed records the event as usual. A connector that scans the text records
  none where the old and the new text both state the old and the new figures.

**Who may write a band.** Three sources state one, and `correct_pay_periods`
corrects one; `db/pay_band.py` holds the rule all of them apply.

- **Precedence.** A band has one owner, `jobs.disclosed_source`. A writer
  replaces a band its own source owns, or one a weaker source owns. Strongest
  first: a structured field on the listing, then the posting's text, then its
  page, which is read only while the text states no pay and so fills that gap.
  The full rule is in [field-authority.md](field-authority.md#4-pay).
- **Clearing.** A writer clears only a band it owns, and only when its source
  can say there is no pay. A connector that scans the posting's text where its
  source prints pay (`pay_from_text` in `connectors/detail/`) clears its own
  band when a complete read with text finds none there. A connector that reads
  a structured salary field (Ashby, OpenAI) never clears: a posting with no pay
  field and one whose employer withdrew a band both arrive as no field at all.
- **The place key.** Every writer records the place it chose the band for, so
  a posting that moves city is owed a fresh read though its text never moved.
- **The stamp.** Every writer records when it wrote and which reader produced
  the figure, and never another reader's version. A correction moves the
  stamp and keeps the source: it corrects what that source stated.
- **History.** Each of the three sources records `disclosed_base` when it
  moves the stated figures, so the same move is visible wherever it was
  published. A correction records nothing: it fixes our reading, not the
  posting. The `pay_periods` pass corrects two readings, a period its amount
  rules out and a band kept in whole units whose quote, or page pay field,
  states the cents; a connector that restates such a band moves nothing either. Where a move is shown is in [field-authority.md](field-authority.md#4-pay).

## The estimate

`enrich/comp.CompResolver` asks its providers in order. The first answer is the
headline; every answer is kept in `comp_sources` for the job detail. No band
below Senior gets an estimate, because no reference data starts lower. Nor does
a level we cannot place (`level_basis` `none` or `unmapped`,
`schema.UNPLACED_BASES`): its band is a guess kept for sorting, so no source
prices it, ours or a plugin's. The pay the posting states still shows.

Each provider answers a `CompEstimate`: a total (`median`, `low`, `high`), a
base range (`base_median`, `base_low`, `base_high`), or both. A missing part is
unknown, never zero.

### RoleBand's own estimate

Built in `plugins/reestimate.SourceInputs.resolver`, in this order:

| Order | Provider | Reads | Range |
|---|---|---|---|
| 1 | `comp_providers/table.ReferenceTableProvider` | Stored per-level rows from RoleBand's own sources, keyed by company, the job's family and band; a family with no row reads `REFERENCE_FAMILY` | median ±15% |
| 2 | `comp_providers/static.StaticCompProvider` | The seed on the rung the band reads (`levels/pay.seed_range`, `seed_median_usd` in `levels/atlas/rungs.csv`), the `REFERENCE_FAMILY` figure; any other family reads it borrowed | median ±20% |
| 3 | `enrich/builtin_pay.BuiltinPayProvider` | Our dataset's per-level base | base ±15%, no total |

The built-in provider is on by default; `ROLEBAND_BUILTIN_PAY=false` turns it
off (`config.Settings.builtin_pay_enabled`). Its base comes from
`enrich/level_pay.level_bases`, one figure per company, family and band, from
one kind of evidence, never mixed:

1. **filed**: government wage filings (`levels/atlas/title_pay.csv`). The
   filed title goes through the same `classify_family` and `read_level` a
   posting does, at use time. A filing has no department, so an engineer whose
   subject reads as marketing or legal ("Compliance Engineer") prices nothing
   (`_filed_family`). A plain title that states no level reads entry where nine in
   ten of its filings are at wage level I, or the one rung of a flat firm. A title
   whose level the reader cannot place, and that ranks the person or leads people
   ("Engineering Manager"), is not plain and prices nothing (`_is_plain`).
2. **posted**: ranges the company posts at a known rung or band
   (`pay_grades.csv`, `pay_bands.csv`, `posted_pay.csv`). `posted_pay.csv`
   keeps the stated ranges of directory companies as well as named ones
   (`company_discovery.posted_pay_companies`,
   [0061](decisions/0061-our-posted-pay-covers-the-directory.md)); a directory
   title prices a level only where it states one the generic ladder reads. A title that
   names two levels ("Senior to Staff", "Project Manager/Senior Project Manager",
   "(Senior) Consultant") states neither (`level_mapper.names_two_levels`).
   Filed or posted, an engineer of a plant, site, supplier or physical discipline that
   `classify_family` can only call software or infrastructure ("Process
   Engineer") prices nothing
   ([0078](decisions/0078-the-job-a-title-names-decides-its-family.md)).
   A row of the two measured tables keeps the family it was measured in and one
   anchor title; where that title names another family's job, the range prices
   nothing (`level_pay.measured_grades`). An anchor that is plain software, names
   no family, or is a head of production, whom a department can overrule, keeps the
   stored one, since the row holds no department to settle it. Reading a posting's level from its range still uses every row.
   The newest year is read first, then a year at a time back until five postings are
   behind the figure (`POSTINGS_TO_LEAVE_OLDER_YEARS`), so a year that has just begun
   joins the one before it instead of replacing it; on a tie a newest year with at least half the postings decides
   ([0084](decisions/0084-a-thin-new-year-joins-the-one-before-it.md)). For a year both
   sources hold, `posted_pay.csv` answers, since its postings include the measured
   ranges' anchors.
3. **estimated**: collected aggregate points (`estimated_pay.csv`), placed on a
   rung by the atlas alone (`enrich/estimated_pay.py`).

Where a key has both, the filed figure leads from five filings up
(`FILINGS_TO_LEAD_POSTED`); below that the posted range does
([0075](decisions/0075-a-few-filings-yield-to-the-posted-range.md)). A filed
figure outside the range gives way to it, however many filings made it, when the
range rests on three postings or more (`POSTINGS_TO_REFUTE_FILED`) and is no older
than the filings
([0079](decisions/0079-filings-outside-the-posted-range-yield-to-it.md)). Fewer
filings still price a key with no posted range, and a collected aggregate fills
the keys left. Filings read their latest year alone. No fallback to another family
or parent company: a key with no evidence is absent. The published `level_base.csv` contains company,
family, band, base and stock amounts only; the company API adds policy-based
bonus and a total only where all components are known. It carries no source
labels, original-rung references, collection dates or evidence counts.

The company baseline calls these values **Estimated**: they describe a level,
not the salary stated for a particular posting. A posted midpoint is calculated,
while its underlying range is employer-stated. Job detail keeps the distinction
between a posting's stated components and estimated ones. The vocabulary for
collected base, bonus and equity is Estimated throughout the application.

`enrich/builtin_pay.build_rows` adds a bonus row only where the company policy
answers one (a target, or 0 at a company that pays none) and no equity row,
so this provider answers a base and never a total. Its rows contain values and
matching keys without traceability metadata, and are cached on disk by a
fingerprint of `BUILD_SOURCES`.

A stored rung answers the components it states (`comp_providers/table.py`):
a total and a base, or a base alone, which is a base estimate with the total
unknown. Components are never added up into a total.

Within one source an answer for the job's own family leads any borrowed one,
then the widest answer leads (`enrich/comp.CompResolver`,
[0058](decisions/0058-the-jobs-own-family-leads-a-borrowed-estimate.md)). A
stored row read from `REFERENCE_FAMILY` for another family and the seed for a
job of any family but that one are borrowed, and say so (`detail.borrowed`,
the family read in the provenance). So a designer whose company our dataset
prices for design reads that base, not the reference family's total, and a
family with no row of its own reads the seed labelled borrowed. Among answers
of the same standing a base-only answer stands only when nothing else answers
the total, so a plugin that publishes base pay alone moves the base estimate,
and ours keeps the seed's total beside a stored base of the reference family.

### A plugin's estimate

While a plugin is selected for `pay.levels`, a second resolver reads that
plugin's rows and nothing else. Every job keeps both estimates in
`job_comp_estimate`; `jobs.comp_*` is a copy of the selected source's, which
every list, sort and filter reads. Neither source fills a gap in the other: a
company the plugin has not read has no plugin estimate, and the job detail
says it is not covered.

### Re-estimating

An estimate is a function of the job's stored fields and the reference set.
`plugins/reestimate.py` hashes that set (the estimate's code and atlas files in
`ESTIMATE_SOURCES`, the provider record, and the exact rows read). When the
hash moves, every job is re-estimated in batches, and the switch lands in one
transaction with one `reference_change` record instead of a per-job event. If
you make the estimate read a new file, add it to `ESTIMATE_SOURCES`
(`tests/test_reestimate.py` checks each path exists, and follows the estimate's
imports into `tracker.levels` and `tracker.comp_providers` so a module it reads
cannot be left out).

**Until a switch lands, every reader shows the applied set.** A batch writes
each source's row for its jobs to `job_comp_estimate_staged`, stamped with the
target, and nothing a reader reads. The batch that lands the switch moves the
staged rows into `job_comp_estimate`, copies the shown source's onto
`jobs.comp_*` and flips `reference_state.applied_fp`, in one transaction. So
mid-switch, or after a switch that stopped part way, a job's list row, its
detail with the per-provider breakdown and the package, an offer's comparison,
the agent's evidence and the pay trend all show the applied set's figures, and
then all show the new set's. A reader of a source's estimate reads
`job_comp_estimate` or `jobs.comp_*`, never the staged rows
([0060](decisions/0060-a-re-estimate-stages-its-rows.md)). A switch that stops
keeps its staged rows and resumes from its cursor; one overtaken by a newer
target starts again, and its staged rows are dropped when the newer one lands.

The hash never covers a job's own fields (company, band and its basis, family,
place, title).
Code that moves them outside a scan calls `reestimate.refresh_jobs(ids)`: the
levels backfill, the role reclassify (pass and script) and a held row's fresh
read do. It re-estimates those jobs under the set that applies: settled, their
rows and the list's copy; mid-switch, the jobs the move has already passed,
staged with its rows (the move reaches the rest); if the set itself moved,
nothing, since the re-estimate
that follows recomputes every job. A new writer of those fields must call it too.

### Which rung a band reads

A band is coarser than a ladder (Microsoft's 65, 66 and 67 are all
`principal`). `levels/ladder.rung_for_band` picks the rung a band reads its pay
from: inside the band, the lowest rung with seed pay, else the lowest; a band
the company has no rung in reads the nearest rung below. `levels/pay.pay_label`
names that rung's lookup label. `comp_package.choose_rung_row` prefers the
stored row that names that rung, by its label or any alias against any
spelling the atlas holds for the rung (its lookup label, code or aliases), so
two sources that spell one rung differently read the same row; else the
median candidate by base, never row order.
The estimate (`pay_level_index`) and the package (`select_baselines`) both go
through it, so the median beside the package is read from the same row.

**Every figure is for one country, and prices postings in that country only.**
A posting's pay country is the one country every place it names lies in
(`taxonomy/locations.pay_country`): a posting naming places in two countries,
or none, has no pay country and shows no estimate and no measured split. Our
own data (the dataset, the seed pay and our stored rows) is US pay
(`comp_providers/base.OUR_PAY_COUNTRY`), so it answers US postings only. A
plugin's rung is for the `country` it states; one that states none prices no
posting. Readers match a row to the posting by country (`pay_level_index`,
`package_rows`, `comp_package.country_rows`); the company page shows US rows
(`profiles/read.py`), and so does the estimate in Insights' company
table ([the company table at one level](#the-company-table-at-one-level)).
Posted pay on Insights is read per country instead
([Posted pay on Insights](#posted-pay-on-insights)).

Of the US rows, only those that can stand for US pay are read
(`analytics/comp_market.us_rows`), by the estimate, the package and the company
page alike. A row that states its country is US pay exactly
when it states the US. A row that states none (ours, read for the US) is held
to the floor: a median base under $45,000 is set aside, and so is every such
row of a company and family whose priced rows are at least half under it.
Interns are exempt. Another country's rows are not held to the US floor.

## The package, component by component

`build_job_package` looks up the measured split for the job: the stored row at
company, family and band whose base, bonus and stock are all known
(`is_split`; a measured 0 is a value). The job's own family gives
`split_source = measured`; otherwise it borrows another family at the same
band in `taxonomy/comp_families.BORROW_ORDER` order (`cross_family`); with no
row it falls back to `heuristic`. A measured or borrowed split carries the row's
`provider` and `as_of` as `split_provider` and `split_as_of`, and Job detail
names them under the split ("Split from Levels, as of Oct 1").

### When the posting states a yearly base band

| Component | Estimator, first that applies | Provenance |
|---|---|---|
| Base | The stated band | `stated` |
| Bonus | 1. the posting's stated percentage × base; 2. the row's bonus/base ratio × base; 3. the company policy's target midpoint (`levels/pay.bonus_ratio_for`); 4. the heuristic's flat share (`analytics/comp_split.BONUS_PCT`) | `stated` for 1, else `estimated` |
| Equity | 1. the row's annualised grant (`stock_usd`) as a point, widened to 0.60..1.40 (`_EQUITY_SPREAD_LOW/HIGH`), `equity_basis = measured_grant`; 2. otherwise a share of the stated base from the heuristic, `equity_basis = ratio` ([The heuristic split](#the-heuristic-split)) | `estimated` |
| Total | The sum of the segments shown | `estimated` |

Bonus is a ratio of base because companies set it that way: a level-set target
percentage. Equity is a dollar grant sized by level from its own budget, so it
is never scaled off the two ends of a base band; doing that would turn a band's
geographic spread into an equity spread. The package shows annualised equity
(per year, vesting over time), not year-1 cash.

A segment that comes to zero (a company that pays no bonus, or grants no stock)
is left out rather than drawn as an empty sliver. The total is always the sum
of the segments the user sees.

### When the posting states no band

With an estimated total, the total is split by the same ratios (row, then
policy bonus, then heuristic) and every segment, including base, is
`estimated`, with `equity_basis = ratio`. A company whose people pick their own
cash and equity mix is not split (`employee_election`): the estimate stands
whole. With only an estimated base (the
built-in provider), the package shows one estimated base segment and no total:
bonus and equity are unknown, not zero.

### The heuristic split

With no measured split, the package reads shares that are the same for every
company (`analytics/comp_split.heuristic_ratios`): equity is a share of the
year's total pay that rises with the level, from none for an internship to the
largest share at Director+, and every level names its own share, so no
early-career role reads more stock than a senior one. The bonus is the company's stated
rule or else a flat share of the total, and base is the rest. Whatever the
bonus, equity stays the level's share of the total: a company that pays no
bonus does not get a larger equity share for it. A company's own facts enter
only as stated rules: its bonus rule, and an equity rule of `none`, which
draws no equity segment. No company has an equity multiplier of its own; a
company whose figures need one needs measured rows instead. Every figure built
this way is `estimated`, and nothing checks the shares against stated pay.

### When a band is not split

`no_split_reason` says why the stated figure is shown whole. A yearly base the
posting states is still the bar's one stated segment, with no bonus, equity or
total beside it ([0006](decisions/0006-stated-base-without-a-level.md)): the
reasons below are about the parts RoleBand models, not about the employer's own
figure. The three that would draw a figure as something it is not, an unclear
basis, a period that is not a year and a stated total, draw no segment.

| Reason | When |
|---|---|
| `hourly`, `monthly` | The period is not a year. When the band is base, the package carries the rate as `yearly_base`, a full-time year of base salary (2,080 hours, or twelve months), which Job detail shows as the headline with the rate as posted under it ([0018](decisions/0018-a-rate-reads-as-a-yearly-base.md)). No bonus, equity or total is built on it. |
| `period_unclear` | The amount fits a month and a year, and the posting's words settle neither. Shown with no unit. |
| `basis_unclear` | The posting did not say what the band covers, and no rule settles it (outside the US and Canada, a selling role, or a range called total or cash pay). Splitting it would assume base. |
| `total_compensation` | The band is total pay; it is the headline, `stated`. Where the posting calls it on-target earnings (`pay_disclosure.names_on_target_earnings`, read from the posting's text, so Job detail sets it), `on_target_earnings` is true and the headline names it base plus commission: equity is never in it. |
| `employee_election` | The company states that each person picks the cash and equity mix: `equity_rule = employee_election` or `equity_vehicle = cash_election` in the atlas (Netflix is one). No figure of its is split, whether a stated total, a stated base or an estimated total. |
| `plugin_without_split` | A plugin answers pay and its rows give no split for this level. Our heuristic and policy are our data and never split a plugin's figure. |
| `plugin_not_covered` | A plugin answers pay and has not read this company. |
| `not_us_pay` | RoleBand answers pay and the posting's pay is not US pay: another country, or places in several. Our split is measured on US pay only. |
| `level_unplaced` | The posting names no level, or one we cannot place. Its band is a guess, so no row is read for it: no bonus, equity or total is built on it, and nothing is reconciled against it. A stated yearly base is still shown. |

While a plugin answers pay, the package also omits the offer `policy` line,
which is RoleBand's data.

## The Stock tab

Insights' Stock tab sums the same packages Job detail shows: both build a
role's package through `api/comp_packages.role_package`, from the shown
source's estimate, the band the posting states, the company's rungs for the
posting's country and whether the level is placed. A role therefore reads the
same on both screens (`test_a_role_reads_the_same_package_on_job_detail_and_the_stock_tab`).

`analytics/stock_trajectory.build_comp_trajectory` takes each split package's
parts at the middle of their ranges. A company's row is the median total of its
roles, split by each part's dollar-weighted share, so its parts add up to its
total. Each part says where it comes from:

| Source | Base | Bonus | Equity |
|---|---|---|---|
| `posted` | the posted base range | the posting's stated percentage | |
| `company_rule` | | the company's stated bonus rule, none included | the company's equity rule of `none`: "No equity", never 0% |
| `measured` | | a pay row for the company and level | a pay row for the company and level |
| `estimated` | the estimated total, split | the split heuristic | a share of base |
| `mixed` | the company's roles differ | | |

A company whose people pick the cash and equity mix gets a row of its own with
its total and no split, and no price move changes it. One of its roles with no
total, stated or estimated, is counted apart with the rest. Every other role with a
pay figure but no split is counted apart by reason: the package's
`no_split_reason`, `not_us_pay` for any posting whose pay is not US pay (the tab
is in US dollars), `base_only` for a role priced by a base alone (posted or
estimated) with no total, and
`level_unplaced` for an estimate the package built nothing on. A role with no
pay figure is not counted.

The tab's offer calculator works on the person's own figures.
`GET /api/statistics/offer-terms` (`stock_trajectory.build_offer_terms`) gives
it what a company states and nothing else: listed or not and its ticker
(resolved as the table resolves them), its stock type, its vesting schedule
with who states it (a schedule longer than four years is not offered), its bonus
rule and whether its sign-on bridges vesting. A listed company carries the last
quote the prices job stored, in dollars, only while a price key is saved; the
route never asks the feed. In the calculator only equity moves with the slider:
a grant in dollars scales by the move, shares by today's price, options by the
price above their strike and never below zero. A private company's grant
follows the ratio of the valuation the person tests to the one it was priced
at. A schedule summing to 99% (thirds) vests the whole grant; any other sum is
read as typed and shown.

### The offer

The calculator's offer is the person's one offer attached to no application,
a row of `pursuit_offers`; their private-company valuations are one
`app_settings` row keyed by company slug, which every offer at that company
reads (`user_profile/offer.py`). Each keeps the time it was saved.
`GET /api/profile/offer` reads both; `PUT` and `DELETE /api/profile/offer` keep
or forget the offer, and `PUT` and `DELETE /api/profile/offer/valuations/{company}`
one company's valuation. Forgetting the offer keeps the valuations. The API
refuses a figure the shape cannot hold (negative, not finite, a schedule over
100% or longer than four years) and stores nothing; a stored row the current
shape cannot read comes back as nothing, never as other figures. At most
`MAX_VALUATIONS` companies are kept. None of these routes is a usage action
(`api/usage_counter.py` lists them as not counted), so no usage event says
anything about an offer, not even that one was saved. With agent access on, the
person's assistant reads both through `offer.get`, unless the person keeps the
offer from assistants ([0019](decisions/0019-assistants-read-the-offer.md)). Why the
database and not the browser: `docs/decisions/0003-offer-in-local-database.md`.

### An application's offer

An application keeps one offer of its own, a row of `pursuit_offers` with the
calculator's terms, a currency, a start date, the deadline and the person's
negotiation notes ([0052](decisions/0052-an-offer-belongs-to-its-application.md)).
`GET /api/offers` lists every offer kept, each with its comparison;
`PUT`, `PATCH` and `DELETE /api/jobs/{job_id}/pursuit/offer` record, change and
forget one, and `POST .../offer/attach` makes the calculator's offer the
application's. Every write names the revision it read and is refused with
`offer-moved` when the offer changed since. None of these routes is a usage
action. The dashboard's offer form starts a new offer in the currency its
posting states pay in (the application card's `pay_currency`), else in that of
the first of the person's places inside a country with one (`GET /api/offers`
lists their countries as `place_countries`; the dashboard's
`money.currencyForPlaces`, the pay floor's mapping, names the currency), else in
US dollars. The API itself chooses nothing: a `PUT` that leaves `currency` out
records US dollars.

`user_profile/offer_compare.compare_offer` reads an offer against its role; the
Pipeline reads it through `GET /api/offers`, and any other reader of an offer's
comparison calls the same function: the assistant's `offer.compare` reads one
application's offer through it, with a ref for each figure it can cite (a
stated band of unclear basis or period keeps its figures and has none), and
`offer.notes.patch` drafts its notes
([0056](decisions/0056-an-assistant-drafts-offer-notes.md)). `offer.get` does
not compare: it reads the Stock tab's offer and the valuations. The offer is
taken by the year in its own currency: base, target bonus, a year of the grant
on average over the schedule's years (valued as the calculator values it today,
a private grant by the company's kept valuation, a schedule adding to more than
the grant vesting it once; a kept valuation's prices are dollars, and the Stock
tab's valuation form says so, so shares in another currency take only a price
typed with the offer, and without one they need a price per share in the
offer's currency, never a valuation) and their sum, `total`, read only when the base, the
bonus and the grant are each given (a 0 typed for the bonus or the grant is
none, a blank one is not given); the sign-on is a one-off and in no total. Two kinds of evidence stand beside it,
each compared on its own and never combined:

| Evidence | What it is | Compared with | Not compared, and said so |
|---|---|---|---|
| `stated` | the band the posting states, as Job detail reads it | the offer's base, or its total for a band of total pay; for a band of total pay the posting calls on-target earnings (`names_on_target_earnings`, as Job detail names it), its base and target bonus, figure `on_target`, since equity is never in it | not read yet, none stated, another currency, a rate by the hour or the month, a band of no stated basis |
| `estimated` | the shown source's estimate for the role's level, company and place | the offer's base against an estimated base, its total against an estimated total | no estimate, a level that is a guess (`UNPLACED_BASES`), a figure borrowed from another job family (`family_borrowed`: the family its provenance names is not the role's, so its ranges are shown and the offer is placed in neither), another currency |

An offer missing the figure a comparison reads is `offer_figure_missing`, never
zero, and a grant that cannot be valued (no price, strike, valuation or share
count) leaves the total out and names what it lacks. A stated band with one
edge has no middle: the offer is placed only past that edge, and otherwise not
placed. Each piece of evidence
carries `ref` (`job:<id>:stated`, `job:<id>:estimate:<source>`), so a note can
name the figure it cites.

The deadline is a reminder filed with the pursuit reminders
(`notifications/offer_expiry.py`): it rings from `NOTICE`, three days, before
`expires_at`, and on past it, until the application ends or the offer is
removed. A changed deadline replaces its reminder, so it rings unread again.

## A role list's Base column

The Board and the pipeline's List show one figure per row, of one kind: base
salary. A total is never shown there, because postings state a base and the
built-in estimate answers no total; job detail shows the package.

| The row knows | The cell shows | Its hover, also read to screen readers |
|---|---|---|
| A posted base range (`jobs.disclosed_*`, basis `base`, a period the row can write) | The low end with `+` (`$150K+`), or one figure when both ends read the same; per hour or month with its unit, in the posting's currency, never converted | The posted range |
| Otherwise an estimated base (`jobs.comp_base_median`) | That figure (`$180K`), in its currency | Estimated from the level |
| Neither | Nothing; screen readers hear that it is not known | Why, when a plugin answers pay and has not read the company |

`api/serializers/jobs.posted_base` decides which posted range a row carries
(`pay_disclosure.ROW_PAY_PERIODS`, checked by `pay_period.effective_period`:
the period rule in [Reading stated pay](#reading-stated-pay): a stored `unclear` stays unclear and shows
the estimate instead, as does a stored period the size rules out; an amount
only a year can hold reads as yearly whatever other period is stored; a band
with no stored period reads by its size), and the dashboard's
`payShown.baseShown` writes the cell. The `base_pay` sort and the `base_min`
and `base_max` filters read `db/queries/jobs.base_pay`, the same rule in SQL,
as US dollars a year: an hourly or monthly rate counts as its full-time year
(`pay_period.PERIODS_PER_YEAR`) and another currency at its rough rate in
`pay_numbers.USD_PER_UNIT`
([decision 0065](decisions/0065-pay-in-a-list-compares-as-dollars-a-year.md)).
The compared figure is never shown. A shown range never falls back to the
estimate the row does not show (`test_api_jobs_sort.py` checks the two agree on
every case). A row with no base, or one in a currency the table does not hold,
compares with nothing: it sorts last and passes no bound. While a bound is set,
the filter column counts those roles and `base_unknown` keeps them. Money a
search query names applies as these bounds. The agent tools keep their own
estimate filter and sort (`comp_min`, `comp_median`: the total, else the
estimated base), compared in dollars at the same rates.

## Posted pay on Insights

Insights' Compensation tab opens on what employers post, not on the estimate
(`analytics/comp_stats.build_posted_pay`, the `posted` block of
`GET /api/statistics/compensation`).

- **The unit is a distinct range.** A range (company, low, high) at one level
  counts once, however many roles carry it: an employer posts one range per
  level and place and hangs many roles off it.
- **The figure.** A level's typical range runs from the median low to the
  median high of its ranges; its middle half spans the 25th to 75th
  percentile of the ranges' midpoints. A level shows a figure only with at
  least `POSTED_MIN_EMPLOYERS` employers and `POSTED_MIN_RANGES` ranges;
  below that it shows its counts and what a figure needs.
- **One country, one currency.** A role counts for its pay country (above).
  A country's figure is in the currency most of its ranges at a placed level
  use, and its ranges in any other currency are counted apart. Nothing is converted or
  annualised. The tab opens on the US and the person's own levels, and lists
  each of the person's countries even with no range, so the screen can say
  so.
- **What is read.** Yearly base pay only. Each role left out is counted
  under its reason in `excluded`: a range that is total compensation or
  unclear (`not_base`), per hour or month or of a size its period rules out
  (`not_yearly`, `pay_period.effective_period`), a placeholder that is no pay
  at any size, such as $1 to $2 (`implausible`), no pay country (`no_country`),
  or a level read from the range itself (`placed_by_pay`, `LevelBasis.PAY_GRADE`:
  counting it would describe pay by pay). A low salary is still a salary: no
  floor above the size classes applies. `excluded` counts across all
  countries; each country's own `excluded` counts its roles only, so the note
  under a country's heading never counts another's. Every role left out that
  names several countries or none, whatever its reason, is counted again in
  `without_country`, which each country's note says, as no country holds it. A role whose level we
  cannot place is counted apart in `not_placed`, never inside a level.
- **The estimate stays apart.** No panel aggregates the estimate: a median of
  lookups describes our own reference data, not a market. Each company's own
  estimate is its cell in the company table below, read only for roles whose
  pay country is the US and whose estimate is in US dollars. Base pay and an
  estimated total never share an axis.

## The company table at one level

`GET /api/statistics/pay-table` (`analytics/pay_table.py`) answers which
companies to target at the person's level: one row per company hiring at that
level in one country, read the same way the level's own figure is.

- **Which roles are the country's.** A company has a row when any place one of
  its roles lists lies in the country, as Insights' place filter takes a role.
  Its posted cell reads only the ranges of roles whose pay country is that one
  (above), so a role listing places in several countries puts the company in
  the table and its range in no country's figure; the cell says so.
- **The row's figure.** The median low to the median high of the company's
  distinct ranges at the level, with each range and the roles on it. The order
  is the middle of that figure, highest first: the top end alone would rank an
  employer posting one wide national range above one posting narrow ranges per
  city at the same middle. A company with no range shown follows by open roles,
  then by name, whatever its estimate.
- **The estimate.** The role's stored estimate, read through the posting that
  prices the role (`db.queries.jobs.priced_at`, `base_only_role_conds`), the
  posting the daily pay record reads, so one role is never priced from two
  postings. A base estimate names the level and the disciplines it pooled; a
  total names the rung it read, and only where a seed answered it
  (`comp_providers.static`), since the built-in base reads no single rung. With
  several disciplines the cell is the span of their estimates, never an average
  no lookup gives. Estimates are US pay, so another country has none.
- **Equity.** Only what the employer itself states (`levels.pay.stated_equity`):
  the stock type, the vest schedule, its own rule of none, or that each person
  picks the mix. An estimated fact is not stated, and a rule that merely sizes
  the grant tells a reader nothing, so neither shows. No share is ever drawn
  here: without a measured split every share would be the heuristic one, one
  constant per level (see "The heuristic split").
- **The share posting a range.** Over the row's own checked roles at that level
  and country, which is what the cell's figure rests on. The tab's own tile
  counts every country and level and says so.
- **The skill filter** narrows the table alone, over the skills the table's
  roles name (`ELIGIBLE_REQUIREMENT`), offered once at least
  `SKILL_MIN_ROLES` of them name one. No dollar figure is ever shown per skill:
  an employer sets a range per level and place before any skill.
- **Pay by discipline** (advanced) reads the level's own rule per discipline,
  and withholds a discipline below the minimums or where one employer posts
  more than `DISCIPLINE_MAX_EMPLOYER_SHARE` of its ranges.

## Checks beside the headline

Both checks say an input (the level or the family) is probably wrong, never
that the employer pays unusually. Neither rewrites `split_source`.

| Field | Question | Fires |
|---|---|---|
| `reconciliation` | Does the stated band's top match the measured base for this level? Only for a USD yearly base band against an exact-family row. | ratio above 1.50 (`stated_above_measured`) or below 0.75 (`stated_below_measured`) |
| `market_gap` | Does the package total match the estimate's median? USD only. | `abs(ratio - 1) > 0.50` (`diverges`) |

The thresholds sit outside the ordinary spread on purpose: a range that spans
locations and adjacent levels has a top well above a median, and the package
total and a median total disagree by a wide margin as normal statistics.

Job detail never shows the median. A gap under 50% is the two statistics being
different, not the offer being low, and a gap past it says the level or the
family is wrong; neither tells the person anything about the posting.

## Company offer policy

`levels/pay.PAY_POLICIES` loads one `levels/model.PayPolicy` per company from
`levels/atlas/company_facts.csv` (one fact per row, with who states it:
`employer` or `estimated`).

| Fact | Values |
|---|---|
| `bonus_rule` | `pct_of_base`, `none`, `unverified` |
| `equity_rule` | `dollar_grant_by_level`, `tc_target_minus_base`, `employee_election`, `none`, `unverified` |
| `vesting` | annual fractions as stated, e.g. `25/25/25/25` |
| `grant_term` | `one_year` or `vested_at_grant`; company profile only, a job package never reads it |
| `sign_on_bridges_vesting`, `base_cap_usd`, `annual_refresh`, `equity_vehicle` | as stated |

Per-rung facts sit on the rungs in `levels/atlas/rungs.csv`: `seed_median_usd`
and the bonus target range `bonus_low`, `bonus_high`. `bonus_ratio_for` returns
`0.0` for a `none` company, the target midpoint for a `pct_of_base` rung, and
`None` (use the next estimator) when unverified. A company that pays no bonus
and a company nobody checked are different answers, and the UI shows unknown,
never zero, for the second. `levels/pay.describe` puts the policy on the
package, and the company profile is the one surface that states it: it prints
each fact with who stated it and marks the ones searched for and not found. A
posting's pay panel states none of it, because the bonus and equity it shows
come from the band's own shares whatever the policy says, so a sentence there
would describe a figure it did not produce.

Every built-in company must have a policy entry and a seeded rung at Senior,
Staff and Principal: blueprint checks `offer_policy` and `pay_reference` in
`blueprint.py` name what is missing.

## Where things live

| Question | Lives in |
|---|---|
| Which rung is which band | `levels/atlas/` files, loaded by `levels/companies.py`; `levels/ladder.band_for`, `levels/words.resolve_band` |
| The rung the employer printed on the posting | `taxonomy/stated_level.py` into `jobs.raw_level`; banded through `levels/atlas/printed.csv` |
| Which family a role borrows from | `taxonomy/comp_families.py` (`REFERENCE_FAMILY`, `BORROW_ORDER`, `borrow_rank`) |
| The heuristic split, where nothing is measured | `analytics/comp_split.py` (`_EQUITY_PCT_BY_BAND`, `BONUS_PCT`, `heuristic_ratios`) |
| What the offer calculator fills in for a company | `analytics/stock_trajectory.build_offer_terms`, `GET /api/statistics/offer-terms`; the arithmetic in `dashboard/src/features/statistics/offerModel.ts` |
| Where the person's offer and valuations are kept | `user_profile/offer.py`, `/api/profile/offer` |
| How an offer is read against its role's pay | `user_profile/offer_compare.py`, `/api/offers` |
| Stated pay against the user's pay floor | `analytics/pay_floor.floor_check` |
| Each company's posted range and estimate at one level | `analytics/pay_table.py`, `GET /api/statistics/pay-table` |
| The equity facts a company itself states | `levels/pay.stated_equity` |
| Comparing our base with a plugin's per-level rows | `python -m scripts.bench_level_pay compare` |

## Rules

- A yearly band whose basis is `unclear` is read as base in the package when
  the role does not sell (`taxonomy.roles.sells` is False); a sales role's or
  an unknown family's stays whole. The stored `pay_basis` keeps `unclear`, so
  pay built from postings never counts it as a stated base. An hourly or
  monthly base rate becomes a year only as the package's `yearly_base`, a
  base salary, never a total; a rate whose basis stays `unclear` gets no
  year; never split a stated total.
- The employer's figure leads Job detail's pay panel whenever the posting
  states one; a split stated base leads as the total built on it, with the
  base on its own line under the headline. An estimate with no employer
  figure in it is the headline only where the posting states none, and is
  never shown beside a figure the employer gave that has no split.
- Never price a level we cannot place. Its band is kept for sorting only: it
  gets no estimate, and nothing is built on it. The base the posting states is
  not priced by us, so it is still shown
  ([0006](decisions/0006-stated-base-without-a-level.md)).
- Equity's range comes from equity's own tolerance, never from the width of
  the base band. For the same reason `tc_target_minus_base` is not used as a
  second equity estimator: evaluated at both ends of a posted band it rebuilds
  equity's spread from the base band.
- Never add a pay multiplier for a family (for example `ml_ai_research`). A
  family with no row of its own borrows and is labelled `cross_family`; a
  borrowed split is never called measured, and a borrowed estimate never
  leads one for the job's own family.
- At a company whose `bonus_rule` is `none`, a measured bonus is a one-time
  sign-on, not annual pay.
- A posted band can rule a rung out, never locate one: posted bands are wider
  than the gap between adjacent rungs. So never fit a rung mapping to pay, and
  never feed `reconciliation` back as an automatic re-level; that would turn a
  guess into a fact and make the check meaningless.
- The package and the median beside it read the same row (`choose_rung_row`).
- Profile's pay floor is compared, never converted: only a yearly band in the
  floor's currency is checked; a total or unstated band can only be below.
- Per-company level and pay literals live in `levels/atlas/` and nowhere else;
  `tests/test_levels_model.py` fails if a known per-company table name is
  defined anywhere under `tracker/`.
