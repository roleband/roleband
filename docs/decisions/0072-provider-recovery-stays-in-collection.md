# 0072: Provider recovery stays in collection

## Context

A provider can ask a client to come back later, lose a connection, or answer
while serving an incomplete listing. These observations lead to different
actions. The Board and assistants still have the postings already collected,
and scan history can report which sources are current.

## Decision

- Honour the provider's requested pause. A delay within the inline allowance
  can be retried on the same transport. A longer delay releases the worker and
  holds its transport scope. A company of the same run that had sent nothing
  when the hold began is deferred: it records no failure and stays due. The
  scheduler records the pause for later scans under the usual cooldown cap. A
  successful read cannot shorten that pause.
- Probe the machine's network when a listing fails on the wire, stalls, or ends
  because failed requests opened the circuit. A parser error or a local client
  pool timeout supplies no evidence of an offline machine.
- If a valid Workday listing repeats pages, or is short by more than the noise a
  long walk over a moving board leaves, use the facets in its
  first answer to recover sightings within the same request budget. Every
  child keeps the original query and route. An HTTP refusal or failed request
  leaves further attempts to the transport and scheduler. An incomplete parent
  cannot supply absence evidence. See [Workday's coverage rule](0071-workday-facets-add-sightings-without-absence-evidence.md).
- Report routine provider incidents in scan history and Coverage. Tell users
  about changes to postings they follow and actionable single-board address
  changes in the notification feed. A provider incident alone does not ring.

## Route selection and delivery

The collector pins a recovery catalog for each reconciliation run, including
companies asked to join that run. Each recipe matches the exact company,
adapter, board token, and region. The same runner handles reviewed static HTML
and JSON listings. The catalog constrains each candidate to one HTTPS host and
listing path. Paged candidates share that path and stay within the recovery
page budget. Source policy applies to the primary binding and the recipe's
robots rules apply on every use. Shared pacing continues on the same host.
Any fallback yields sightings through the existing canonical posting writer. A
recipe can state less than the posting's own board does, so for a posting
already held it records only that it was seen. A new posting is stored from it.

A candidate must corroborate its source against known requisition identities.
An empty, incomplete, mismatched, or ambiguous recipe read cannot take over.
When the primary needs recovery, the collector prefers verified postings per
request, then response bytes and elapsed time among measured alternatives.
It keeps a verified selection in the binding's existing source-run history
and periodically tries the primary. Two clean primary reads confirm recovery.
The Workday adapter also remembers a useful native facet read. It still reads
the original first page. It goes straight to the facets only when their counts
cover the search within the request budget, and it reads the rest of the
original listing when the postings they return fall short of its count. A search
at the result window always reads its reachable rows first. Recovered listings
keep closure authority withheld.

Cross-run service cooldown is keyed to the actual tenant host on a provider
with independent hosts. A missing board or a malformed listing supplies
binding evidence. Shared providers require two independent bindings to agree
on ambiguous failures before those failures are treated as service pressure. A
provider with one followed company has no second binding, so its own failures
count. A read that Workday's own facets completed ends the host's backoff, and a
read a recipe completed on another host leaves it as it was.
Explicit service refusals and requested pauses keep their existing precedence.

A packaged Mac release trusts recovery data signed by its data edition keys.
The recovery catalog uses a separate edition store, with the same signed
manifest format and withdrawal rules as published datasets. An hourly
supervisor job checks for data at most daily in line with automatic update
preferences. The next scan reads the verified snapshot without an app
restart. An invalid, unsupported, or unreachable edition leaves the installed
snapshot available. An expired or withdrawn edition falls back to another
valid snapshot or the engine's built-in recovery methods. A new collection
primitive still ships with the engine.

### Publishing recovery data

Keep the catalog in `roleband/roleband-data` as `recovery/catalog.json`.
The engine accepts the catalog format with integer `format` 1 and a list of
`routes`. Each route specifies `company`, `adapter`, `board_token`,
`board_region` (which can be null), and a v1 listing `recipe`. Validate
the exact binding, route policy, and canonical IDs with a bounded replay
before publishing. A recovery edition publishes its manifest, signature and
catalog under a recovery release tag.

From `backend/`, run `python -m tracker.workflows.recovery_catalog --validate
<catalog-path>` to check a proposed catalog. Use `python -m
scripts.prepare_recovery_edition --help` to prepare recovery-only assets from
a data commit using an authorized release key. Publish the three assets
under the matching stable `recovery-<id>` release. Withdraw a faulty edition
by naming it in a newer signed edition.

## Consequences

- Known postings remain available for local search and incremental assistant
  reads while a provider is recovering. Their freshness follows recorded
  sightings and complete scans.
- Request counts, retries, response bytes, and per-source results can be
  compared without collecting the request or response body in diagnostics.
- Each adapter can add a bounded recovery strategy where its own responses
  supply a reliable signal and an eligible alternative query.

## Alternatives considered

- Trying a different fetch tier after a refusal would disregard the source's
  collection policy.
- Treating a reconstructed listing as complete would let a hole in the
  fallback close postings the provider might still list.
