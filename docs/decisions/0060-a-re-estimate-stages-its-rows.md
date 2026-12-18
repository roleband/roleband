# 0060: A re-estimate stages its rows until the switch lands

## Context

A change to the reference set re-estimates every job, in batches that commit
and resume, and the switch lands in one transaction that flips
`reference_state.applied_fp`. Every job keeps each source's estimate in
`job_comp_estimate`, and `jobs.comp_*` copies the shown source's, which every
list, sort and filter reads.

Not every reader reads that copy. Job detail, the package on the Stock tab, an
offer's comparison, the agent's evidence and the pay trend read each source's
own row, with its per-provider breakdown. A batch that writes those rows before
the switch lands shows the new set in a job's detail while its list row shows
the old one, and a switch that stops part way leaves them apart until it
resumes.

## Decision

- A re-estimate's batches write each source's row to a staging table
  (`job_comp_estimate_staged`), stamped with the target set, and never to a
  table a reader reads.
- The batch that lands the switch moves the rows staged for its target into
  `job_comp_estimate`, copies the shown source's onto `jobs.comp_*` and flips
  the applied set, in one transaction, and empties the staging table.
- A reader of a source's estimate reads `job_comp_estimate` or `jobs.comp_*`,
  never the staged rows.

The rule is in [pay.md](../pay.md#re-estimating).

## Consequences

- Every reader shows the applied set's figures, breakdown included, until the
  switch lands, and then the new set's, at the same moment as the list.
- The transaction that lands a switch writes every job's rows, not only the
  copy on `jobs`: a copy of rows the earlier batches computed and committed.
  The final batch stages its own jobs in that transaction, so a killed landing
  rolls back to the cursor before it. The next call estimates the final
  batch's jobs again and lands the switch; every earlier batch stays staged.
- A switch overtaken by a newer target restarts from the first job; the rows
  staged for it are dropped when the newer one lands.
- `tests/test_reestimate.py` reads Job detail over the API after a switch that
  stopped part way, and checks that a staged row carries every column of an
  applied one.

## Alternatives considered

- **Readers select a row by its fingerprint and fall back to the list's
  copy.** The copy holds the shown source's figures only: mid-switch a detail
  would lose its breakdown, and the agent's evidence and the pay trend would
  drop every job the switch had reached.
- **Keep the old figures on the same row, in extra columns.** Every reader that
  reads the row would have to know which columns apply, and a source the switch
  adds would show a row with no figures before it lands.
- **Move the staged rows in chunks, a commit each.** A reader between two
  commits would see half a switch, the defect this record removes. The work a
  killed process could lose is the estimates, and the batches already commit
  those one at a time; the landing only copies them.
