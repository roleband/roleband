# Field authority

Who writes a posting's level, description, places and pay, who wins, what
clears, and what the posting inventory can replay. Read it before changing a
writer of any column below. Paths are under `backend/tracker/` unless written
in full. Change a row here in the same change as its writer, clearing rule or
gate. How pay figures are computed is in [pay.md](pay.md).

## Three facts that hold for every field

| Fact | Where | Consequence |
|---|---|---|
| Collection admits postings for [the Board or Top picks](decisions/0046-collect-for-the-board-and-top-picks.md). | `workflows/collection.py`: only kept rows reach `enrich/enricher.build_enriched` and `db/repo.upsert_job`. | A held row outside both filters keeps its columns, except what `repo.refresh_held_reads` carries from the scan's read: places when one classifies into a location group, and title, family, track and worlds when the board retitled the posting. |
| The writer re-projects scope from stored columns. | `workflows/pipeline.py` `_RunWriter._commit` calls `scope/projection.recompute_saved_scope`; held rows the scan judged out are marked by `repo.apply_scope_state`, after `refresh_held_reads`. | Scope comes from the stored columns under the scope saved now (current places and title, the stored level), not from the scan's verdict. |
| Post-passes see touched rows only. | `workflows/run_persistence.py` collects upserted ids and held rows `refresh_held_reads` changed; `workflows/post_passes.backfill_missing_descriptions` and inventory promotion add theirs. | A held out-of-scope row the scan did not change is never re-read by a touched-id pass (text pay, embeddings, content fingerprint). |

## 1. Printed rung and level

Columns on `Job` (`db/models.py`): `raw_level`, `level_band` (not null),
`level_confidence`, `level_basis`, `family`, `track`. In memory:
`RawJob.raw_level` and the `EnrichedJob.level_*` fields (`schema.py`). The
posting inventory mirrors them.

| Question | Answer |
|---|---|
| Writers of `raw_level` | Listing adapters that print a rung (Greenhouse, Apple, Accenture, SmartRecruiters). Detail text through `connectors/detail._note_stated_level`, which never overwrites a rung the listing gave. `repo.refresh_listed_rungs`, from the inventory, as the first step of `workflows/relevel.relevel_jobs`. Persisted by `repo._apply_fields`. |
| Writers of `level_band`, `level_confidence`, `level_basis` | The scan: `enrich/enricher.annotate` calls `enrich/level_mapper.read_level`, and reads again after the detail fetch. Inventory admission (the inventory's reading). `relevel_jobs` through `repo.set_job_levels` (the `levels_backfill` post-pass, whole table, every run). `backend/scripts/backfill_level_bands.py`. |
| Who wins | Last write wins. In a run the scan writes first, then `levels_backfill` rewrites; relevel's reading stands until the next scan. Within one reading, `read_level` decides: the printed rung first, then the company's own title vocabulary, then the posted pay grade (a measured range stands for its year and later ones until it is measured again or a later year's postings end it, [0083](decisions/0083-a-measured-range-stands-until-measured-again.md)), then generic title words, with early-stage markers (intern, new grad) and rung-naming company rules placed by `read_level` itself; `none` when nothing reads. |
| Fallback | No reading gives band `mid`, confidence unconfirmed, basis `none`. Relevel reads `raw_level`, else `taxonomy/stated_level.stated_level` over the description, and only for a company where `levels/ladder.prints_rungs_in_text` holds. A NULL `level_basis` reads as `generic`. |
| Missing, failed, absent | Basis `none`: the title states no level. Basis `unmapped`: it states one RoleBand cannot place. `raw_level` NULL covers three cases nothing distinguishes: nothing printed, detail not read (inside the refresh window), or the detail read failed. |
| Stamp | None per row; relevel re-derives every row each run. The inventory records its classifier fingerprint in `app_settings` (`db/inventory_store.CLASSIFIED_WITH_KEY`). History lives in `JobObservation.payload`, and a `changed` lifecycle event records a `level_band` move. |
| Clearing | `level_band` is never NULL. `_apply_fields` overwrites `raw_level` with whatever the scan holds, `None` included. `refresh_listed_rungs` never writes NULL, and relevel never writes `raw_level`. |
| Downstream | Scope re-projection on a scan write and in relevel. A `changed` event (upsert only) feeds tracked-role notifications. Relevel re-estimates the jobs whose band moved, or whose band became placed or unplaced, since an unplaced band gets no estimate (`workflows/relevel.py`, `reestimate.refresh_jobs`); a row admitted from the inventory starts with no estimate. Lineage re-checks a posting when its band changes (`lineage/detect.lineage_input_key`). Place sets and comp metrics are rebuilt from the corpus each run. |
| Inventory replay | The inventory captures the row in `collection.retain()` before hydrate and before the post-read level re-read. Listing-printed rungs replay (`refresh_listed_rungs`); text-stated rungs and pay-grade evidence do not. |
| Scope gate | Held out-of-scope rows keep their old level columns. `refresh_listed_rungs` covers `raw_level` only (listing-printed, open rows, inventory newer than the row). It reads a row under its own key and under each binding's alias for it (`job_source_identities`), and the newest read that prints a rung decides. `refresh_held_reads` moves `family` and `track` only with a new title, never the level. A discovery scan never updates a held open row (`run_persistence.discovery_should_persist`). |

## 2. Description

Columns: `description_html`, `description_text`, `description_sections`,
`description_fetched_at`, `content_hash`, `content_changed_at`.
`RawJob.description_complete` describes one read and is not stored.

| Question | Answer |
|---|---|
| Writers | `repo._apply_fields`, when `raw.description_complete` is true or the row is new (input from `connectors/detail.structure_job_detail` after `hydrate`). `post_passes.backfill_missing_descriptions`: open rows with no text, non-empty text only. `workflows/posting_text.OpenTextReads`: an open row with no text a person opened (`POST /api/jobs/{id}/description`), non-empty text only, read and stored as the backfill reads and stores it (`posting_text.read_text`, `repo.fill_blank_description`), then its search vector and fingerprint. `backend/scripts/backfill_severed_pay_sections.py`. `backend/scripts/refetch_descriptions.py`: open rows of one adapter fetched before a cutoff, non-empty text only. Inventory admission writes blank text. The fingerprint is written by `content.fingerprint_content`, over touched ids only. |
| Who wins | A complete read overwrites. An incomplete read never downgrades held text. The backfill and a read on open only fill gaps, checking the row under a row lock, so a scan that writes after the check waits for their commit and writes over it. A detail read that holds the whole text but cannot isolate the pay its source prints (`connectors/detail/base.pay_unread`) is complete: its text is stored and stamped, so the posting is not fetched again every scan. It is a failover, so it states no band and clears none; the text pass reads the band. |
| Line kinds | Each section's `lines` says what each non-empty line of its content is, one kind a line, written with the text by `connectors/detail/structure.label_sections`. Absent on a row read before kinds were kept and where the source gives no sign; the row gains them at its next read. They are for display: `content_hash`, the requirements hash and the agent commands read the words without them (`schema.section_words`). |
| Fallback | A new row accepts listing or search text. Text is built from the sections, else from the HTML. Rows still blank wait for the backfill queue, or are read when a person opens one (Job detail's `description_readable`: the company is collected, its adapter reads a posting alone, and the row names no other source). |
| Missing, failed, absent | Missing: text and `description_fetched_at` are NULL. A failed hydrate leaves a drift note and keeps the held text. A posting that serves no text records nothing in the backfill and is selected again every run. An open whose read found no text stores nothing; the API process remembers it for `ON_OPEN_COOL_DOWN_SECONDS`, so another open answers `failed` without a request unless it asks again (`retry`). No column tells these apart. |
| Stamp | `description_fetched_at`, set only when the text is non-empty. `content_hash` is md5 of title plus text; `content_changed_at` moves when it does. |
| Clearing | Only a listing-carried source (`description_complete` defaults to true) that sends empty content writes NULL text, and it leaves the old `description_fetched_at`. |
| Downstream (on `content_changed_at`) | Embeddings, the text pay pass (`disclosed_comp.owed_ids`), the posting page queue, relevance review, the search vector, lineage through `embedded_at`. A text stored on open moves the search vector and the fingerprint at once; requirements and the embedding follow when a run next touches the row. |
| Inventory replay | None. The inventory keeps no description, by design (privacy and size), so admitted rows start blank. |
| Scope gate | Collection hydrates rows either filter admits, within each filter's detail allowance. Text fetched to settle eligibility is kept only when either filter admits the row. The backfill puts unplaced Board roles first. |

## 3. Places

Columns: `locations`, `location_groups`, `location_cities`, `workplace_type`,
`listed_workplace_type` and `source_facts.locations`. `disclosed_place_key` belongs to the pay pass.
There is no scalar country or city column.

| Question | Answer |
|---|---|
| Writers of `locations` | Listing adapters, and hydrate overrides in the adapters that read places from the posting page (Workday, Avature, SmartRecruiters, SuccessFactors). `connectors/listing/base.BaseAdapter.place_from_page`. `BaseAdapter.keep_held_places` reuses recently read page places. Persisted unconditionally by `repo._apply_fields`. `backend/scripts/backfill_google_places.py` drops a searched country the listed places already name from stored Google rows. |
| Writers of groups and cities | `repo._apply_fields`. `post_passes.reclassify_places` through `repo.set_job_places` (scope is recomputed): the whole table once after a classifier change (`enrich/inventory.classifier_fingerprint`), and the run's own rows otherwise; the domain and role passes work the same way. `backend/scripts/backfill_location_groups.py` (does not recompute scope) and `backend/scripts/backfill_location_cities.py`. |
| Who wins | This scan's `RawJob` wins outright. Within one read, the detail page beats the listing. For `workplace_type`, the posting's own words beat the careers site's field ([Workplace](#workplace)). |
| Fallback | Places read within the refresh window are reused (`known_places`) for count-only or generic rows. The listed place stays when the page names none, unless the adapter passes `clear_listed_place`. `workplace_type` defaults to unknown. |
| Missing, failed, absent | In `place_from_page` a failed read and a page that names no place take the same branch. `[]` can also mean `place_gate` or `place_read_allowed` refused the page read. `workplace_type` `unknown` means not stated or not read, `unclear` that the posting contradicts itself. |
| Stamp | None. Known-place freshness borrows `description_fetched_at`. |
| Clearing | Every write replaces `locations`, `[]` included; but a row with `[]` fails the location axis, so a held row in that state is not written and keeps its places. A rescan inside the description refresh window skips hydrate, so places a detail page supplied give way to the listing's, except at SmartRecruiters, which keeps recently read page places. |
| Downstream | `location_groups` feed `in_scope`. The text pay pass re-reads a row when its `pay_place_key` moves. Place sets are rebuilt each run. Lineage re-checks a posting when its places change. The content hash ignores places, and a place move emits no lifecycle event. |
| Inventory replay | The inventory keeps `locations` (after `place_from_page`, before hydrate), `workplace_type` and `location_groups`. Listing places and listing-time page places replay; hydrate-only places do not. Count-only rows outside the role gate stay unresolved. |
| Scope gate | A held out-of-scope row takes the listing's places when one classifies into a location group (`refresh_held_reads`, with or without the inventory), with its groups and cities, and reads its workplace again, over the listing's field unless that is unknown. A listing with no place, or a count-only card ("Multiple Locations", "62 Locations"), withdraws none. A discovery scan never updates a held open row. `place_gate` blocks page place reads outside both role scopes; one only Top picks needs draws on its detail allowance (`place_read_allowed`). |

### Workplace

`workplace_type` is where the job is done: `onsite`, `remote`, `hybrid`, `unclear`
or `unknown`. `listed_workplace_type` keeps the careers site's own field; empty, it
means `workplace_type` is that field, unread.

| Question | Answer |
|---|---|
| Reader | `tracker/workplace.py` (`effective_workplace`). Six clues: a place that says it, the title, a #LI tag, a labelled line, "this role is ...", and the days asked for in the office. |
| Who wins | Clues that agree, over the site's field. On-site for some days of the week is `hybrid`; any other contradiction is `unclear`. With no clue, the site's field. |
| Not read | A posting whose text does not read as English, and one with no text: both keep the site's field. |
| Writers | `repo.settle_workplace`, wherever a write moves the text, title, places or field (`_apply_fields`, `refresh_held_reads`, `fill_blank_description`, the two description repair scripts). `post_passes.reread_workplaces` reads the whole table once after the reader changes, in committed chunks. |
| Readers | The Radar filter offers `unclear` beside the three answers. Top picks treats it as `unknown`: a scope that admits postings with no stated work mode admits it, and no rule excludes it. |
| Inventory | Holds the site's field only, as it holds no text. So a scan stores a posting top picks would admit on that field even when its words put it out; the row keeps the text, and the feed's gate leaves it out. |

Why: [0082](decisions/0082-a-postings-own-words-say-where-the-job-is.md).

## 4. Pay

Stated band: `disclosed_base_min`, `disclosed_base_max`, `disclosed_currency`,
`disclosed_pay_basis`, `disclosed_pay_period`, `disclosed_snippet`,
`disclosed_confidence`, `disclosed_bonus_pct`, `disclosed_source`
(`connector`, `text` or `page`), `disclosed_place_key`, and the stamps
`structured_at`, `structured_prompt_version`. Estimate: `jobs.comp_*` and one
`job_comp_estimate` row per source. `source_facts.compensation` holds the
page's pay tiers and retrieval state.

| Question | Answer |
|---|---|
| Writers of the stated band | Connector: `repo._apply_fields` when `raw.source_disclosed_comp` is set (detail connectors fill it through `connectors/detail/base.source_disclosed_comp_from_text`); it stamps `structured_at` and `CONNECTOR_READER_VERSION`. Text: `intelligence_runtime/disclosed_comp.extract_disclosed_comp` (each run reads its touched ids newest first, then the open rows still owed a read, in-scope then oldest first (`disclosed_comp.backlog_ids`), each up to `intelligence_max_per_run`; `workflows/backfill_disclosed_comp.py` for a full pass). Page: `workflows/posting_pages.apply_page` (background drain, and a read when a posting is opened). `disclosed_comp.correct_pay_periods` corrects stored periods from any source. |
| Writers of the estimate | `enrich/comp.EstimateSet` resolves RoleBand's estimate and, while a plugin is selected for pay, the plugin's; `enricher.build_enriched` carries both; `repo.upsert_job` writes `jobs.comp_*` (the selected source) through `_apply_fields` and every source's row through `repo.write_estimates`. `plugins/reestimate.reestimate` rewrites every job when the reference set changes. |
| Settling an unclear basis | Every writer passes its basis through `pay_disclosure.settle_band` with the job's family, title and band: an `unclear` band whose posting defines bands per kind of role becomes base (non-sales) or total (sales); otherwise one its paragraph calls a salary becomes base. The stated bonus share is read after, against the settled basis. Stored connector and page bands are settled by `disclosed_comp.settle_stored_bands` (run from `backfill_disclosed_comp`), never by the text pass. A family that changes later does not re-settle a band until its writer writes it again. |
| Who wins | Connector beats text beats page. A connector band overwrites any band; the text pass skips connector rows (`owed_ids`); a page read never replaces a text or connector band; the text pass replaces a page band when the text states one. |
| Fallback | Text with no band falls back to the page band. The text pass reads the pay section, else the full text. The estimate falls back through providers in order ([pay.md](pay.md)). |
| Missing, failed, absent | One reading for every reader, `pay_disclosure.disclosure_known`: a stored band is stated pay whoever wrote it; no band and `structured_at` NULL is "not read yet"; no band and `structured_at` set is absent. The text pass has no failed state: a row with no text is stamped processed and nothing is withdrawn. The page keeps failed apart (`RETRIEVAL_FAILED`, band kept) from absent (page band cleared). A connector that sends no band keeps the stored band, unless it scanned the posting's text in a complete read (`raw.pay_looked`) and the band is its own: then the band is cleared. The four retrieval states live only in `source_facts`. |
| Stamp | `structured_at`; `structured_prompt_version` (the parser version, or a version pinned in settings); `disclosed_source`; `disclosed_place_key`; `source_facts.compensation.observed_at`; one `ai_task_log` row per text read. The estimate carries `comp_provenance`, `comp_ref_fp` and, per source, `job_comp_estimate.ref_fp` and `estimated_at`. |
| Clearing | The text pass clears a text band (every `disclosed_*` column) when the text states no band and the page states none; it never clears a page band. A page read clears a page band on absent. A connector band is cleared by its own connector when that connector reads pay from the posting's text (`pay_from_text`) and a complete read with text finds none; a structured reader's band (Ashby, OpenAI) is never cleared. Nothing clears `structured_at` in bulk: `backfill_disclosed_comp --force` re-reads rows the text pass last read before it started (resumable with `--force-before`), and the severed-sections and `refetch_descriptions` scripts clear it on the non-connector rows they rewrite. `comp_*` is overwritten by every scan that estimates, NULL included (a resolver miss, below Senior, inventory admission); a row with a deferred estimate keeps its figures, unless the read moved what they are computed from (band, basis, family, place or title): the writer then re-estimates it from stored data. |
| Downstream | `owed_ids` re-reads on stale text, a new parser version or a moved place. The page queue needs `structured_at`, no band and `in_scope`. Relevel reads every stored band for the pay-grade tier, which feeds level and scope. Each of the three writers records a `changed` event with a `disclosed_base` detail when it moves a stored band's bounds; a first reading is not a move. The text pass records one only when the posting moved since its last read (its text changed or its first place did); a re-read for a new parser version or a forced re-read is our reading changing, so it rewrites the band and records nothing, as `correct_pay_periods` records nothing, since it corrects our reading. Notifications classify the event as `comp_up` or `comp_down`, whichever writer moved the band, when both sides state the same bounds in the same currency and period. The feed reads one run's events, so a page read on open, which belongs to no run, reaches the posting's history only. A `comp_median` move is a `changed` event only under the same reference set; a reference change is one `reference_change` record. Lineage re-checks a posting when its stated pay changes. Comp metrics rebuild each run. |
| Inventory replay | None: the inventory keeps no pay. Observations keep incoming tiers (upserted rows only) and RoleBand's estimate. |
| Scope gate | The text pass reads touched ids and every open row still owed a read, in scope or not, in-scope first; a moved place is owed only through the touched ids, since the scan that moves it touches the row. Closed rows are read only when a run touches them or by the backfill command. The page drain requires `in_scope`. The scan's pay resolver runs for Board matches. |

## Replay and privacy

`posting_inventory` keeps an allowlisted row (`enrich/inventory.InventoryRow`:
listing facts, level reading, places), never descriptions, raw payloads or
pay. A repair can replay only listing-printed rungs and listing-time places;
everything else needs a fresh read. Assume no fuller rebuild.
